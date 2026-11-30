"""NetworkGuard — Enforces physical classroom Hotspot access for attendance while keeping remote tools open."""

from __future__ import annotations

import ipaddress
import socket
from typing import Dict, List, Optional


class NetworkAccessError(PermissionError):
    """Raised when a remote client (at home or cafeteria) attempts an in-class Hotspot-only action."""


class NetworkGuard:
    """Verifies whether a client request originates from the lecturer's classroom Hotspot/router subnet."""

    DEFAULT_CLASSROOM_SUBNETS = (
        "192.168.137.0/24",  # Windows Mobile Hotspot default subnet
        "172.20.10.0/24",    # macOS / iOS Hotspot subnet
        "172.16.0.0/12",     # Private LAN / Hotspot Class B range
        "192.168.43.0/24",   # Android Hotspot subnet
        "192.168.0.0/16",    # Local classroom router LAN
        "10.0.0.0/8",        # Private LAN subnet
        "127.0.0.0/8",       # Localhost / lecturer machine
    )

    # Strictly Mobile Hotspot subnets ONLY — excludes campus/home Wi-Fi (10.0.0.0/8, 192.168.0.0/16, 172.16.0.0/12)!
    STRICT_HOTSPOT_SUBNETS = (
        "192.168.137.0/24",  # Windows Mobile Hotspot
        "172.20.10.0/24",    # iOS / macOS Personal Hotspot
        "192.168.43.0/24",   # Android Mobile Hotspot
        "192.168.42.0/24",   # Android USB / Wi-Fi tethering
    )

    def __init__(self, allowed_cidrs: Optional[List[str]] = None) -> None:
        cidrs = allowed_cidrs if allowed_cidrs is not None else list(self.DEFAULT_CLASSROOM_SUBNETS)
        self.allowed_subnets: List[ipaddress.IPv4Network] = [
            ipaddress.IPv4Network(cidr, strict=False) for cidr in cidrs
        ]
        self.strict_hotspot_subnets: List[ipaddress.IPv4Network] = [
            ipaddress.IPv4Network(cidr, strict=False) for cidr in self.STRICT_HOTSPOT_SUBNETS
        ]

    def is_strict_hotspot_client(self, client_ip: str, allow_loopback: bool = False) -> bool:
        """
        Return True ONLY if client_ip belongs to an actual Mobile Hotspot subnet
        (192.168.137.x Windows, 172.20.10.x iOS/macOS, 192.168.43.x Android).
        Strictly REJECTS shared campus/home Wi-Fi ranges like 10.x.x.x or 192.168.1.x!
        """
        cleaned = self.normalize_ip(client_ip)
        if not cleaned:
            return False
        if allow_loopback and cleaned in ("127.0.0.1", "::1", "localhost"):
            return True
        try:
            addr = ipaddress.IPv4Address(cleaned)
        except ValueError:
            return False
        return any(addr in subnet for subnet in self.strict_hotspot_subnets)

    @staticmethod
    def normalize_ip(raw_ip: str) -> str:
        """Normalize a raw IP string (strip proxy list/whitespace and IPv4-mapped IPv6 prefix)."""
        if not raw_ip:
            return ""
        cleaned = raw_ip.split(",")[0].strip()
        if cleaned.startswith("::ffff:"):
            cleaned = cleaned.replace("::ffff:", "", 1)
        return cleaned

    def is_classroom_network(
        self,
        client_ip: str,
        pinned_classroom_ip: str = "",
        allow_local_subnets: bool = True,
    ) -> bool:
        """
        Return True if client_ip belongs to the lecturer's classroom Hotspot:
        - When pinned_classroom_ip is set (Cloud Hotspot-IP pinning), an exact match with the
          lecturer's outgoing Hotspot NAT IP is accepted.
        - When allow_local_subnets=False (Cloud mode), ONLY the pinned classroom IP is accepted
          (prevents home/cellular users or loopback probes from bypassing the Hotspot check).
        - When allow_local_subnets=True (Local LAN/Hotspot mode), standard private Hotspot
          subnets (192.168.137.0/24, 172.20.10.0/24, LAN, localhost) are accepted.
        """
        cleaned = self.normalize_ip(client_ip)
        if not cleaned:
            return False

        pinned = self.normalize_ip(pinned_classroom_ip)
        if pinned and cleaned == pinned:
            return True

        if not allow_local_subnets:
            return False

        if cleaned in ("::1", "localhost"):
            return True
        try:
            addr = ipaddress.IPv4Address(cleaned)
        except ValueError:
            return False
        return any(addr in subnet for subnet in self.allowed_subnets)

    def verify_attendance_access(
        self,
        client_ip: str,
        network_mode: str = "auto",
        pinned_classroom_ip: str = "",
        allow_local_subnets: bool = True,
    ) -> bool:
        """
        Verify whether the student request is allowed to mark attendance.

        Parameters
        ----------
        client_ip : str
            Client IP address from the HTTP request.
        network_mode : str
            - "auto": Inspect real client_ip against classroom Hotspot subnets or pinned Cloud Hotspot IP.
            - "hotspot": Simulated classroom Hotspot connection (192.168.137.x) for live demo.
            - "remote": Simulated student at home / campus cafeteria on external network (blocked).
        pinned_classroom_ip : str
            Lecturer's outgoing Hotspot NAT IP pinned when attendance is opened in Cloud mode.
        allow_local_subnets : bool
            True for local LAN server; False for Cloud mode (enforces exact pinned IP match).
        """
        mode = (network_mode or "auto").strip().lower()
        if mode == "remote":
            raise NetworkAccessError(
                "גישה נחסמה: דיווח נוכחות אפשרי רק בחיבור ל-Hotspot הכיתתי של המרצה! "
                "(Attendance check-in is blocked from home/external networks. "
                "Offline Homework Review & Q&A remain open.)"
            )
        if mode == "hotspot":
            return True

        if not self.is_classroom_network(
            client_ip,
            pinned_classroom_ip=pinned_classroom_ip,
            allow_local_subnets=allow_local_subnets,
        ):
            raise NetworkAccessError(
                f"גישה נחסמה מכתובת חיצונית ({client_ip}): יש להתחבר ל-Hotspot הכיתתי של המרצה כדי לסמן נוכחות."
            )
        return True

    @staticmethod
    def detect_host_lan_ips() -> Dict[str, str]:
        """Detect the lecturer laptop's active LAN and Hotspot IPv4 addresses for QR code generation."""
        result = {
            "hotspot_ip": "192.168.137.1",
            "lan_ip": "127.0.0.1",
            "preferred_qr_ip": "127.0.0.1",
        }
        hotspot_active = False
        try:
            hostname = socket.gethostname()
            _, _, ips = socket.gethostbyname_ex(hostname)
            for ip in ips:
                if ip.startswith("192.168.137."):
                    result["hotspot_ip"] = ip
                    hotspot_active = True
                elif not ip.startswith("127."):
                    result["lan_ip"] = ip
        except Exception:
            pass

        # Probe active outbound local interface IP (e.g. Wi-Fi adapter)
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.2)
            s.connect(("8.8.8.8", 80))
            routed_ip = s.getsockname()[0]
            s.close()
            if routed_ip and not routed_ip.startswith("127."):
                result["lan_ip"] = routed_ip
        except Exception:
            pass

        if hotspot_active:
            result["preferred_qr_ip"] = result["hotspot_ip"]
        elif result["lan_ip"] != "127.0.0.1":
            result["preferred_qr_ip"] = result["lan_ip"]
        else:
            result["preferred_qr_ip"] = result["hotspot_ip"]
        return result
