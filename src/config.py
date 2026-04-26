from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    gemini_api_key: str
    gemini_model: str = "gemini-2.5-flash-lite"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"

    firecrawl_api_key: str

    microsoft_app_id: str = ""
    microsoft_app_password: str = ""

    max_papers: int = 15

    class Config:
        env_file = ".env"


settings = Settings()
