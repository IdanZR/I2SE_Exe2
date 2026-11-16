"""ISO/IEC 18004 Standards-Compliant QR Code Encoder (Pure Python SVG Generator)."""

from __future__ import annotations

from typing import List

# Version (1..5) parameters for Error Correction Level L (Single Block):
# version: (size, data_codewords, ec_codewords, alignment_centers)
QR_VERSIONS_L = {
    1: (21, 19, 7, []),
    2: (25, 34, 10, [6, 18]),
    3: (29, 55, 15, [6, 22]),
    4: (33, 80, 20, [6, 26]),
    5: (37, 108, 26, [6, 30]),
}

# Galois Field GF(256) with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> List[int]:
    poly = [1]
    for i in range(degree):
        next_poly = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coeff in enumerate(poly):
            next_poly[j] ^= coeff
            next_poly[j + 1] ^= _gf_mul(coeff, root)
        poly = next_poly
    return poly


def _rs_encode(data: List[int], ec_len: int) -> List[int]:
    gen = _rs_generator_poly(ec_len)
    reg = [0] * ec_len
    for byte in data:
        factor = byte ^ reg[0]
        reg = reg[1:] + [0]
        if factor != 0:
            for j in range(ec_len):
                reg[j] ^= _gf_mul(gen[j + 1], factor)
    return reg


def _encode_data_codewords(payload_bytes: bytes, data_cw_count: int) -> List[int]:
    bits: List[int] = []

    def append_bits(val: int, length: int) -> None:
        for i in range(length - 1, -1, -1):
            bits.append((val >> i) & 1)

    # Byte mode indicator = 0100 (4 bits)
    append_bits(0b0100, 4)
    # Character count indicator (8 bits for Versions 1..9 in Byte mode)
    append_bits(len(payload_bytes), 8)
    for b in payload_bytes:
        append_bits(b, 8)

    max_bits = data_cw_count * 8
    term_len = min(4, max_bits - len(bits))
    append_bits(0, term_len)

    while len(bits) % 8 != 0:
        bits.append(0)

    codewords = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for b in bits[i : i + 8]:
            byte_val = (byte_val << 1) | b
        codewords.append(byte_val)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(codewords) < data_cw_count:
        codewords.append(pad_bytes[pad_idx % 2])
        pad_idx += 1

    return codewords


def _compute_format_bits(ec_level_bits: int, mask_id: int) -> int:
    data = (ec_level_bits << 3) | mask_id
    rem = data << 10
    for i in range(14, 9, -1):
        if (rem >> i) & 1:
            rem ^= 0x537 << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def generate_qr_matrix(text: str) -> List[List[int]]:
    """Encode UTF-8 text into a scannable ISO/IEC 18004 QR Code 2D matrix (1=dark, 0=light)."""
    raw = text.encode("utf-8")
    selected_ver = 5
    for ver, (sz, data_cw, ec_cw, align) in sorted(QR_VERSIONS_L.items()):
        if len(raw) <= data_cw - 2:
            selected_ver = ver
            break

    size, data_cw, ec_cw, align_centers = QR_VERSIONS_L[selected_ver]
    data_words = _encode_data_codewords(raw[: data_cw - 2], data_cw)
    ec_words = _rs_encode(data_words, ec_cw)
    all_words = data_words + ec_words

    grid: List[List[int]] = [[0] * size for _ in range(size)]
    is_func: List[List[bool]] = [[False] * size for _ in range(size)]

    def set_func_module(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = 1 if val else 0
            is_func[r][c] = True

    def place_finder(row: int, col: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = row + dr, col + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6 and (dr in (0, 6) or dc in (0, 6))
                    in_inner = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_func_module(r, c, 1 if (in_outer or in_inner) else 0)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        set_func_module(6, i, 1 if i % 2 == 0 else 0)
        set_func_module(i, 6, 1 if i % 2 == 0 else 0)

    # Alignment patterns
    for ar in align_centers:
        for ac in align_centers:
            if (ar < 9 and ac < 9) or (ar < 9 and ac > size - 10) or (ar > size - 10 and ac < 9):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)) else 0
                    set_func_module(ar + dr, ac + dc, val)

    # Dark module & reserved format areas
    set_func_module(size - 8, 8, 1)
    for i in range(9):
        if i != 6:
            if not is_func[8][i]:
                set_func_module(8, i, 0)
            if not is_func[i][8]:
                set_func_module(i, 8, 0)
    for i in range(8):
        if not is_func[8][size - 1 - i]:
            set_func_module(8, size - 1 - i, 0)
        if not is_func[size - 1 - i][8]:
            set_func_module(size - 1 - i, 8, 0)

    # Bit stream of data + EC codewords
    bit_stream: List[int] = []
    for w in all_words:
        for shift in range(7, -1, -1):
            bit_stream.append((w >> shift) & 1)

    # Zigzag upward/downward placement
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        row_iter = range(size - 1, -1, -1) if upward else range(size)
        for row in row_iter:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    bit = bit_stream[bit_idx] if bit_idx < len(bit_stream) else 0
                    bit_idx += 1
                    # Apply Mask 0: (row + c) % 2 == 0
                    if (row + c) % 2 == 0:
                        bit ^= 1
                    grid[row][c] = bit
        upward = not upward
        col -= 2

    # Write 15-bit Format Information for Level L (01) and Mask 0 (000)
    # Bit 14 (MSB) is placed at (8,0) and (size-1,8); Bit 0 (LSB) is placed at (0,8) and (8,size-1)
    fmt = _compute_format_bits(0b01, 0)

    def get_fmt_bit(bit_pos: int) -> int:
        return (fmt >> bit_pos) & 1

    # Copy 1: Around top-left finder
    top_left_coords = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    for idx, (r, c) in enumerate(top_left_coords):
        grid[r][c] = get_fmt_bit(14 - idx)

    # Copy 2: Bottom-left vertical + Top-right horizontal
    second_copy_coords = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for idx, (r, c) in enumerate(second_copy_coords):
        grid[r][c] = get_fmt_bit(14 - idx)

    return grid


def generate_qr_svg(payload: str, pixel_size: int = 160) -> str:
    """Render a standards-compliant QR code SVG with a 4-module quiet zone."""
    grid = generate_qr_matrix(payload)
    n = len(grid)
    quiet = 4
    total_modules = n + quiet * 2
    rects = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_modules} {total_modules}" '
        f'width="{pixel_size}" height="{pixel_size}" shape-rendering="crispEdges">',
        f'<rect width="{total_modules}" height="{total_modules}" fill="#ffffff"/>',
    ]
    for r in range(n):
        for c in range(n):
            if grid[r][c]:
                rects.append(
                    f'<rect x="{c + quiet}" y="{r + quiet}" width="1" height="1" fill="#000000"/>'
                )
    rects.append("</svg>")
    return "".join(rects)
