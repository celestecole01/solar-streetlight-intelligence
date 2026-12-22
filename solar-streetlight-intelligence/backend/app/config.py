from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_prefix="SSI_", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8000
    database_url: str = f"sqlite:///{(ROOT / 'data' / 'database' / 'ssi.db').as_posix()}"
    data_dir: Path = ROOT / "data"
    max_firmware_upload_mb: int = 32
    max_batch_size: int = 500
    max_gap_sec: int = 300
    rate_limit_per_min: int = 600
    weather_enabled: bool = True          # optional Open-Meteo sync; everything works with it off or offline
    weather_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_ttl_sec: int = 10800          # do not re-request more often than this unless forced
    weather_timeout_sec: float = 8.0
    require_signature: bool = False   # if true, /ingest needs X-SSI-Timestamp + X-SSI-Signature
    admin_token: str = ""   # if set, admin routes require header X-Admin-Token
    timezone: str = "Asia/Kolkata"
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    app_version: str = "0.1.0-stage0"


settings = Settings()
