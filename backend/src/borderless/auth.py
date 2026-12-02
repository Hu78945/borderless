import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from .models import Role, User

TOKEN_TTL = timedelta(hours=8)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, salt, digest = stored.split("$")
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(got.hex(), digest)


@dataclass(frozen=True)
class Viewer:
    user_id: int
    role: Role
    company_id: int
    employee_id: int | None

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    def can_see_private(self, company_id: int, employee_id: int) -> bool:
        """Salary, contracts, payslips and leave: the company's admin, or the employee themself."""
        if self.is_admin:
            return company_id == self.company_id
        return employee_id == self.employee_id


def issue_token(user: User, secret: str) -> str:
    claims = {
        "sub": str(user.id),
        "role": user.role.value,
        "company_id": user.company_id,
        "employee_id": user.employee_id,
        "exp": datetime.now(UTC) + TOKEN_TTL,
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def viewer_from_token(token: str, secret: str) -> Viewer | None:
    try:
        c = jwt.decode(token, secret, algorithms=["HS256"])
        return Viewer(int(c["sub"]), Role(c["role"]), int(c["company_id"]), c.get("employee_id"))
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
