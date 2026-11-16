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

    def __init__(self, allowed_cidrs: Optional[List[str]] = None) -> None:
        cidrs = allowed_cidrs if allowed_cidrs is not None else list(self.DEFAULT_CLASSROOM_SUBNETS)
        self.allowed_subnets: List[ipaddress.IPv4Network] = [
            ipaddress.IPv4Network(cidr, strict=False) for cidr in cidrs
        ]

    def is_classroom_network(self, client_ip: str) -> bool:
        """Return True if client_ip belongs to the lecturer's Hotspot or classroom LAN subnet."""
        if not client_ip:
            return False
        cleaned = client_ip.split(",")[0].strip()
        if cleaned in ("::1", "localhost"):
            return True
        if cleaned.startswith("::ffff:"):
            cleaned = cleaned.replace("::ffff:", "")
        try:
            addr = ipaddress.IPv4Address(cleaned)
        except ValueError:
            return False
        return any(addr in subnet for subnet in self.allowed_subnets)

    def verify_attendance_access(
        self,
        client_ip: str,
        network_mode: str = "auto",
    ) -> bool:
        """
        Verify whether the student request is allowed to mark attendance.

        Parameters
        ----------
        client_ip : str
            Client IP address from the HTTP request.
        network_mode : str
            - "auto": Inspect real client_ip against classroom Hotspot subnets.
            - "hotspot": Simulated classroom Hotspot connection (192.168.137.x) for live demo.
            - "remote": Simulated student at home / campus cafeteria on external network (blocked).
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

        if not self.is_classroom_network(client_ip):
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
