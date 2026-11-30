"""Server-side authenticated session management (opaque tokens, RBAC identity store)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import secrets
from typing import Dict, Optional


@dataclass
class UserSession:
    """Server-authoritative authenticated user session (decoupled from course roster membership)."""

    token: str
    first_name: str
    last_name: str
    full_name: str
    email: str
    role: str  # "lecturer" or "student"
    student_id: str = ""
    group: str = ""
    title: str = ""
    in_roster: bool = False
    # Option 3 (Gateway-Cloud): bound when a single-use HMAC Hotspot ticket is redeemed
    hotspot_verified_session_id: str = ""
    hotspot_verified_ip: str = ""

    def to_public_dict(self) -> Dict[str, object]:
        data = asdict(self)
        data.pop("token", None)
        return data


class SessionManager:
    """Issues and verifies cryptographically random server-side session tokens."""

    def __init__(self) -> None:
        self._sessions: Dict[str, UserSession] = {}

    def create_session(
        self,
        first_name: str,
        last_name: str,
        email: str,
        role: str,
        student_id: str = "",
        group: str = "",
        title: str = "",
        in_roster: bool = False,
    ) -> UserSession:
        token = secrets.token_urlsafe(32)
        full_name = f"{first_name} {last_name}".strip()
        session = UserSession(
            token=token,
            first_name=first_name,
            last_name=last_name,
            full_name=full_name,
            email=email.strip().lower(),
            role="lecturer" if role == "lecturer" else "student",
            student_id=student_id,
            group=group,
            title=title,
            in_roster=bool(in_roster),
        )
        self._sessions[token] = session
        return session

    def get_session(self, token: str) -> Optional[UserSession]:
        if not token:
            return None
        return self._sessions.get(token.strip())

    def revoke_session(self, token: str) -> bool:
        if not token:
            return False
        return self._sessions.pop(token.strip(), None) is not None
