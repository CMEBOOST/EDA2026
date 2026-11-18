from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # กำหนดค่าและ Type ให้ตรงกับใน .env
    debug: bool = False
    secret_key: str
    api_timeout: float = 10.0  # มีค่า default เผื่อไว้
    X_API_Key: str
    service_realestate: str
    allowed_hosts: list

    # ตั้งค่าคอนฟิกเพิ่มเติม
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # ถ้าใน .env มีตัวแปรเกินมา จะไม่ error ให้ข้ามไปเลย
    )


# สร้าง instance เพื่อนำไปใช้งาน
settings = Settings()