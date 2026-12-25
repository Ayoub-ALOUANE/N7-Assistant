"""Application configuration loaded from environment / ``.env``.

All variables use the ``DOCUMENT_AI_`` prefix matching ``.env.example``.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]  # document_ai/
APP_NAME = "Document AI API"
APP_VERSION = "1.0.0"
SUPPORTED_OCR_LANGS = ("fr", "en", "ar")


class Settings(BaseSettings):
    app_name: str = APP_NAME
    version: str = APP_VERSION
    host: str = "127.0.0.1"
    port: int = Field(default=8001, ge=1, le=65535)
    log_level: str = "INFO"

    max_upload_mb: int = Field(default=15, ge=1, le=500)
    max_pdf_pages: int = Field(default=5, ge=1, le=100)
    max_image_pixels: int = Field(default=25_000_000, ge=10_000)

    classifier_weights: Path = Path("models/classifier/resnet18_best.pt")
    classifier_confidence_threshold: float = Field(default=0.40, ge=0.0, le=1.0)
    field_confidence_threshold: float = Field(default=0.75, ge=0.0, le=1.0)

    ocr_lang: str = "fr"
    ocr_use_gpu: bool = False
    # PaddlePaddle 3.3.1 + oneDNN fails on Windows CPU; keep false by default.
    ocr_enable_mkldnn: bool = False
    pdf_dpi: int = Field(default=200, ge=72, le=400)

    temp_dir: str = ""
    persist_uploads: bool = False

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        env_prefix="DOCUMENT_AI_",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("ocr_lang")
    @classmethod
    def _validate_ocr_lang(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in SUPPORTED_OCR_LANGS:
            raise ValueError(
                f"Unsupported OCR language '{value}'. "
                f"Supported languages: {', '.join(SUPPORTED_OCR_LANGS)}."
            )
        return normalized

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in ("CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"):
            raise ValueError(f"Unsupported log level '{value}'.")
        return normalized

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def resolved_classifier_weights(self) -> Path:
        if self.classifier_weights.is_absolute():
            return self.classifier_weights
        return BASE_DIR / self.classifier_weights


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
