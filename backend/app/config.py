from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://factorymind:factorymind@localhost:5432/factorymind"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    # mqtt: readings come from the simulator (or devices) over MQTT.
    # embedded: the backend runs the simulator itself (one-container cloud deploys, no broker).
    simulator_mode: str = "mqtt"
    # Raw readings to keep when TimescaleDB (and its retention policy) isn't available.
    readings_retention_hours: int = 48
    cors_origins: str = "http://localhost:3000"
    # A machine with no reading for this long is shown as offline.
    offline_after_seconds: float = 10.0

    # Agents / LLM (free options only: Groq free tier or local Ollama)
    llm_provider: str = "groq"                 # groq | ollama
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    ollama_model: str = "qwen3:4b"
    ollama_base_url: str = "http://host.docker.internal:11434"
    agents_auto_trigger: bool = True
    # An anomaly must stay open this long (or be critical) before agents investigate automatically.
    auto_trigger_after_seconds: float = 30.0

    # Auth. Set AUTH_SECRET in production; DEMO_PASSWORD is the password of the seeded demo accounts.
    auth_secret: str = ""
    demo_password: str = "factorymind"


settings = Settings()
