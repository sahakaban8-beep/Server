import os
import sys
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(dotenv_path: Path) -> None:
    if not dotenv_path.exists():
        return
    with open(dotenv_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip().strip("\"'")
            if key:
                os.environ[key] = val


_bridge_dir = Path(__file__).resolve().parent
_load_dotenv(_bridge_dir / ".env")


def _get_env_int(key: str, default: int) -> int:
    raw = os.getenv(key, "")
    if not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        print(f"Warning: {key}='{raw}' is not a valid integer, using default={default}")
        return default


def _get_env_str(key: str, default: str) -> str:
    raw = os.getenv(key, "")
    return raw.strip() or default


@dataclass
class Settings:
    BOT_TOKEN: str = os.getenv("BRIDGE_BOT_TOKEN", "")
    ADMIN_ID: int = _get_env_int("BRIDGE_ADMIN_ID", 0)

    WORKSPACE: Path = Path(
        os.getenv("BRIDGE_WORKSPACE", str(Path.home() / "projects"))
    )

    OPENCODE_CMD: str = os.getenv("BRIDGE_OPENCODE_CMD", "opencode")
    OPENCODE_TIMEOUT: int = _get_env_int("BRIDGE_OPENCODE_TIMEOUT", 180)
    OPENCODE_MAX_RETRIES: int = _get_env_int("OPENCODE_MAX_RETRIES", 2)
    OPENCODE_MODEL: str = _get_env_str("OPENCODE_MODEL", "deepseek/deepseek-v4-flash")

    OPENCODE_API_KEY: str = os.getenv("OPENCODE_API_KEY", "")
    OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")

    PRIMARY_MODEL: str = _get_env_str("PRIMARY_MODEL", "deepseek/deepseek-v4-flash")
    FALLBACK_MODEL: str = _get_env_str("FALLBACK_MODEL", "")

    NOTIFY_INTERVAL_SEC: int = _get_env_int("BRIDGE_NOTIFY_INTERVAL", 300)

    PROJECTS: dict[str, Path] = field(default_factory=lambda: {
        "CryptoBot": Path("CryptoTradingBot"),
        "Godovshina": Path("Godovshina"),
        "Server": Path("Server"),
    })

    def __post_init__(self) -> None:
        if not self.BOT_TOKEN:
            print("FATAL: BRIDGE_BOT_TOKEN is not set. Check your .env file.")
            sys.exit(1)
        if self.ADMIN_ID <= 0:
            print("FATAL: BRIDGE_ADMIN_ID must be a positive integer. Check your .env file.")
            sys.exit(1)
        if not self.OPENCODE_API_KEY and not self.OPENROUTER_API_KEY:
            print("FATAL: Neither OPENCODE_API_KEY nor OPENROUTER_API_KEY is set. At least one API key is required.")
            sys.exit(1)
        if self.OPENCODE_MAX_RETRIES < 0:
            print("FATAL: OPENCODE_MAX_RETRIES must be >= 0.")
            sys.exit(1)
        if not self.PRIMARY_MODEL:
            print("FATAL: PRIMARY_MODEL must not be empty.")
            sys.exit(1)
        resolved: dict[str, Path] = {}
        for name, rel in self.PROJECTS.items():
            resolved[name] = self.WORKSPACE / rel
        self.PROJECTS = resolved


settings = Settings()
