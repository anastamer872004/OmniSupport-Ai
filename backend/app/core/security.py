"""Password hashing, HS256 JWT token management, RBAC, and rate limiting."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.core.constants import UserRole
from app.core.exceptions import AuthenticationError, AuthorizationError

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32

ROLE_PERMISSIONS: dict[UserRole, frozenset[str]] = {
    UserRole.OWNER: frozenset({"*"}),
    UserRole.ADMIN: frozenset(
        {
            "clinic:read",
            "clinic:write",
            "appointments:read",
            "appointments:write",
            "crm:read",
            "crm:write",
            "workflows:read",
            "workflows:write",
            "users:read",
            "users:write",
            "analytics:read",
            "conversations:write",
        }
    ),
    UserRole.DOCTOR: frozenset(
        {
            "clinic:read",
            "appointments:read",
            "appointments:write",
            "crm:read",
            "crm:write",
            "analytics:read",
            "conversations:write",
        }
    ),
    UserRole.RECEPTIONIST: frozenset(
        {
            "clinic:read",
            "appointments:read",
            "appointments:write",
            "crm:read",
            "crm:write",
            "conversations:write",
        }
    ),
    UserRole.VIEWER: frozenset({"clinic:read", "appointments:read", "crm:read", "analytics:read"}),
}


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Verified user identity extracted from a signed JWT."""

    user_id: UUID
    tenant_id: UUID
    tenant_slug: str
    email: str
    full_name: str
    role: UserRole


class PasswordHasher:
    """Salted scrypt password hashing using Python's standard library."""

    @staticmethod
    def hash_password(password: str) -> str:
        """Hash a plaintext password with a random 16-byte salt."""
        salt = secrets.token_hex(16)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt.encode("utf-8"),
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=SCRYPT_DKLEN,
        )
        return f"scrypt${salt}${derived.hex()}"

    @staticmethod
    def verify_password(password: str, stored_hash: str) -> bool:
        """Verify plaintext password against stored scrypt hash in constant time."""
        parts = stored_hash.split("$")
        if len(parts) != 3 or parts[0] != "scrypt":
            return False
        _, salt, expected_hex = parts
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt.encode("utf-8"),
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=SCRYPT_DKLEN,
        )
        return hmac.compare_digest(derived.hex(), expected_hex)


class JWTTokenService:
    """Compact HS256 JWT issuer and validator with zero external crypto bloat."""

    def __init__(self, secret: str, expire_minutes: int = 720) -> None:
        self._secret = secret.encode("utf-8")
        self._expire_seconds = expire_minutes * 60

    def create_token(self, principal: AuthenticatedPrincipal) -> str:
        """Sign an HS256 JWT carrying tenant, user, and role claims."""
        now = int(time.time())
        header = self._b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
        payload_dict = {
            "sub": str(principal.user_id),
            "tenant_id": str(principal.tenant_id),
            "tenant_slug": principal.tenant_slug,
            "email": principal.email,
            "full_name": principal.full_name,
            "role": principal.role.value,
            "iat": now,
            "exp": now + self._expire_seconds,
        }
        payload = self._b64url_encode(
            json.dumps(payload_dict, separators=(",", ":")).encode("utf-8")
        )
        signing_input = f"{header}.{payload}".encode("ascii")
        signature = hmac.new(self._secret, signing_input, hashlib.sha256).digest()
        return f"{header}.{payload}.{self._b64url_encode(signature)}"

    def decode_token(self, token: str) -> AuthenticatedPrincipal:
        """Validate signature and expiration and return AuthenticatedPrincipal."""
        segments = token.split(".")
        if len(segments) != 3:
            raise AuthenticationError("Malformed authorization token.")

        header_b64, payload_b64, sig_b64 = segments
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(self._secret, signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(self._b64url_encode(expected_sig), sig_b64):
            raise AuthenticationError("Invalid token signature.")

        try:
            data: dict[str, Any] = json.loads(self._b64url_decode(payload_b64).decode("utf-8"))
        except Exception as exc:
            raise AuthenticationError("Invalid token payload.") from exc

        if int(data.get("exp", 0)) < int(time.time()):
            raise AuthenticationError("Authorization token has expired.")

        try:
            return AuthenticatedPrincipal(
                user_id=UUID(str(data["sub"])),
                tenant_id=UUID(str(data["tenant_id"])),
                tenant_slug=str(data["tenant_slug"]),
                email=str(data["email"]),
                full_name=str(data["full_name"]),
                role=UserRole(str(data["role"])),
            )
        except Exception as exc:
            raise AuthenticationError("Incomplete token claims.") from exc

    @staticmethod
    def _b64url_encode(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    @staticmethod
    def _b64url_decode(encoded: str) -> bytes:
        padding = "=" * ((4 - len(encoded) % 4) % 4)
        return base64.urlsafe_b64decode(encoded + padding)


class RBACEnforcer:
    """Checks role permissions and raises AuthorizationError when denied."""

    @staticmethod
    def require_permission(principal: AuthenticatedPrincipal, permission: str) -> None:
        """Verify principal's role grants the requested permission."""
        allowed = ROLE_PERMISSIONS.get(principal.role, frozenset())
        if "*" in allowed or permission in allowed:
            return
        raise AuthorizationError(
            f"Role '{principal.role.value}' does not have permission '{permission}'."
        )


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window API rate limiter."""

    def __init__(self, max_requests: int = 180, window_seconds: int = 60) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client_key: str) -> bool:
        """Record a hit for client_key and return False if limit is exceeded."""
        now = time.monotonic()
        cutoff = now - self._window_seconds
        bucket = self._buckets[client_key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            return False
        bucket.append(now)
        return True
