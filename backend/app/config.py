from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://factorymind:factorymind@localhost:5432/factorymind"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    cors_origins: str = "http://localhost:3000"
    # A machine with no reading for this long is shown as offline.
    offline_after_seconds: float = 10.0


settings = Settings()
