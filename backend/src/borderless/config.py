import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = "postgresql+asyncpg://localhost:5432/borderless"
    jwt_secret: str = "dev-only-secret-change-me-in-production"  # >= 32 bytes for HS256
    # Off = every DataLoader batches one key and caches nothing: the N+1 baseline the benchmark measures.
    batching: bool = True
    max_depth: int = 8
    max_cost: int = 5000
    max_page_size: int = 100

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get("DATABASE_URL", cls.database_url),
            jwt_secret=os.environ.get("JWT_SECRET", cls.jwt_secret),
            batching=os.environ.get("BORDERLESS_BATCHING", "1") != "0",
        )
