"""Cryptographic one-time Hotspot Proof Tickets (HMAC-SHA256) bridging Local Hotspot Gateway -> Cloud Portal."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Any, Dict, Optional


DEFAULT_GATEWAY_SECRET = "smartclass-ariel-hotspot-2026"
DEFAULT_TICKET_TTL_SECONDS = 300


class HotspotTicketError(PermissionError):
    """Raised when a Hotspot proof ticket is missing, forged, expired, mismatched, or already used."""


def resolve_gateway_secret(explicit_secret: Optional[str] = None) -> str:
    """Resolve the shared HMAC secret used between the Lecturer's local Hotspot Gateway and the Cloud Portal."""
    if explicit_secret is not None and explicit_secret.strip():
        return explicit_secret.strip()
    env_val = os.environ.get("SMARTCLASS_GATEWAY_SECRET", "").strip()
    return env_val or DEFAULT_GATEWAY_SECRET


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


class HotspotTicketManager:
    """
    Issues and verifies single-use HMAC-SHA256 signed tickets proving that a student's phone
    physically reached the Lecturer's local Hotspot Gateway (192.168.137.x / 172.20.10.x / 192.168.43.x).

    Anti-cheat properties:
    - Cryptographically signed (HMAC-SHA256, constant-time compare_digest)
    - Short TTL (default 120s) to redeem after QR redirect
    - Bound strictly to active (session_id, session_token)
    - Single-use nonce registry prevents WhatsApp forwarding / replay attacks
    """

    def __init__(self, secret: Optional[str] = None) -> None:
        self._explicit_secret = secret
        self._lock = threading.RLock()
        # nonce -> expiry timestamp (pruned automatically)
        self._consumed_nonces: Dict[str, float] = {}

    @property
    def secret(self) -> str:
        return resolve_gateway_secret(self._explicit_secret)

    def issue_ticket(
        self,
        session_id: str,
        session_token: str,
        client_ip: str,
        ttl_seconds: int = DEFAULT_TICKET_TTL_SECONDS,
        now: Optional[float] = None,
    ) -> str:
        """Create a compact URL-safe signed ticket for one Hotspot-verified phone."""
        clean_sid = (session_id or "").strip()
        clean_tok = (session_token or "").strip().upper()
        clean_ip = (client_ip or "").strip()
        if not clean_sid or not clean_tok:
            raise ValueError("session_id and session_token are required to issue a Hotspot ticket.")
        if not clean_ip:
            raise ValueError("client_ip is required to issue a Hotspot ticket.")

        ts_now = time.time() if now is None else float(now)
        payload = {
            "sid": clean_sid,
            "tok": clean_tok,
            "ip": clean_ip,
            "nonce": secrets.token_hex(12),
            "exp": int(ts_now + max(15, int(ttl_seconds))),
        }
        payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        payload_b64 = _b64url_encode(payload_bytes)
        sig = hmac.new(self.secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
        sig_b64 = _b64url_encode(sig)
        return f"{payload_b64}.{sig_b64}"

    def verify_and_consume(
        self,
        ticket: str,
        expected_session_id: str,
        expected_session_token: str,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Verify signature, expiry, session binding, and single-use nonce; consume atomically."""
        raw = (ticket or "").strip()
        if "." not in raw:
            raise HotspotTicketError("אישור חיבור ה-Hotspot אינו תקין. יש לסרוק מחדש את קוד ה-QR בכיתה.")

        parts = raw.split(".", 1)
        payload_b64, provided_sig_b64 = parts[0].strip(), parts[1].strip()
        if not payload_b64 or not provided_sig_b64:
            raise HotspotTicketError("אישור חיבור ה-Hotspot פגום. יש לסרוק מחדש את ה-QR.")

        expected_sig = hmac.new(
            self.secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
        ).digest()
        expected_sig_b64 = _b64url_encode(expected_sig)
        if not hmac.compare_digest(provided_sig_b64, expected_sig_b64):
            raise HotspotTicketError("חתימת אישור ה-Hotspot אינה תקינה (403). יש להתחבר ל-Hotspot המרצה ולסרוק QR.")

        try:
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        except Exception as exc:
            raise HotspotTicketError("לא ניתן לפענח את אישור ה-Hotspot.") from exc

        ts_now = time.time() if now is None else float(now)
        exp = float(payload.get("exp", 0))
        if exp < ts_now:
            raise HotspotTicketError("תוקף אישור ה-Hotspot פג. יש לסרוק מחדש את ה-QR מהמסך בכיתה.")

        clean_sid = (expected_session_id or "").strip()
        clean_tok = (expected_session_token or "").strip().upper()
        if payload.get("sid") != clean_sid or str(payload.get("tok", "")).upper() != clean_tok:
            raise HotspotTicketError("אישור ה-Hotspot שייך לסבב נוכחות קודם שפג תוקפו! יש לסרוק את ה-QR החדש.")

        nonce = str(payload.get("nonce", "")).strip()
        if not nonce:
            raise HotspotTicketError("אישור ה-Hotspot חסר מזהה חד-פעמי.")

        with self._lock:
            # Prune expired nonces to keep memory bounded
            expired = [k for k, v in self._consumed_nonces.items() if v < ts_now]
            for k in expired:
                self._consumed_nonces.pop(k, None)

            if nonce in self._consumed_nonces:
                raise HotspotTicketError(
                    "אישור ה-Hotspot כבר נוצל במכשיר אחר (קישור חד-פעמי — לא ניתן להעביר). "
                    "יש להתחבר ל-Hotspot של המרצה ולסרוק את ה-QR."
                )
            self._consumed_nonces[nonce] = exp

        return {
            "session_id": payload["sid"],
            "hotspot_ip": payload.get("ip", ""),
            "nonce": nonce,
            "expires_at": int(exp),
        }
