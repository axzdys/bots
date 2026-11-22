"""环境配置读取（值来自 .env / 环境变量）。"""
import os


def env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(key, default)


def env_str(key: str, default: str = "") -> str:
    return os.environ.get(key) or default


def env_int(key: str, default: int = 0) -> int:
    try:
        return int(os.environ.get(key, "") or default)
    except (TypeError, ValueError):
        return default


def env_float(key: str, default: float = 0.0) -> float:
    try:
        return float(os.environ.get(key, "") or default)
    except (TypeError, ValueError):
        return default


def env_bool(key: str, default: bool = False) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def runtime_mode(platform: str) -> str:
    """平台运行模式：simulate（默认）| 真实接入模式。"""
    return env_str(f"{platform.upper()}_MODE", "simulate").lower()
