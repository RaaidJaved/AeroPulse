import os
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    ENVIRONMENT: str = "production"
    DEBUG: bool = False

    # PostgreSQL
    POSTGRES_USER: str = "aeropulse"
    POSTGRES_PASSWORD: str = "aeropulse_secret"
    POSTGRES_DB: str = "aeropulse_db"
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: int = 5432

    # Redis
    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_CHANNEL: str = "events:flight_telemetry"

    # RabbitMQ
    RABBITMQ_HOST: str = "rabbitmq"
    RABBITMQ_PORT: int = 5672
    RABBITMQ_USER: str = "aeropulse"
    RABBITMQ_PASSWORD: str = "aeropulse_secret"
    RABBITMQ_QUEUE_RAW: str = "batches.raw"
    RABBITMQ_QUEUE_DLQ: str = "batches.dlq"
    RABBITMQ_EXCHANGE: str = "aeropulse.exchange"

    # Pushgateway
    PUSHGATEWAY_HOST: str = "pushgateway"
    PUSHGATEWAY_PORT: int = 9091

    # External Data APIs
    OPENSKY_API_URL: str = "https://opensky-network.org/api/states/all"
    NOAA_METAR_API_URL: str = "https://aviationweather.gov/api/data/metar"

    # Ingestor
    INGESTION_INTERVAL_SECONDS: int = 60
    STAGING_DIR: str = "/app/staging"

    # Worker
    WORKER_PREFETCH_COUNT: int = 1
    WORKER_MAX_RETRIES: int = 3
    WORKER_PROCESSING_DELAY_SECS: float = 0.0
    WORKER_METRICS_PORT: int = 8001

    # Ports
    API_PORT: int = 8000
    UI_PORT: int = 8080

    @property
    def postgres_sync_url(self) -> str:
        return f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    @property
    def postgres_async_url(self) -> str:
        return f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    @property
    def redis_url(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/0"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
