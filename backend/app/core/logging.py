"""Structured JSON logging with correlation/request IDs, latency, and PII/secret redaction."""

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="-")
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
tenant_slug_ctx: ContextVar[str] = ContextVar("tenant_slug", default="-")
service_name_ctx: ContextVar[str] = ContextVar("service_name", default="omniclinic-ai-backend")

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_PATTERN = re.compile(r"(?:\+?\d[\d\s\-]{8,14}\d)")
NATIONAL_ID_PATTERN = re.compile(r"\b[23]\d{13}\b")
BEARER_JWT_PATTERN = re.compile(r"(?i)bearer\s+[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+")
SECRET_PATTERN = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|authorization|token|secret|password)\s*[:=]\s*\S+"
)
TELEGRAM_BOT_URL_PATTERN = re.compile(r"/bot\d+:[A-Za-z0-9_-]+")


class LogRedactor:
    """Redacts credentials, JWTs, Telegram bot URLs, and patient PII before log emission."""

    @staticmethod
    def redact(text: str) -> str:
        """Replace tokens, credentials, national IDs, emails, and phone numbers."""
        masked = TELEGRAM_BOT_URL_PATTERN.sub("/bot[REDACTED_TOKEN]", text)
        masked = BEARER_JWT_PATTERN.sub("Bearer [REDACTED_JWT]", masked)
        masked = SECRET_PATTERN.sub(r"\1=[REDACTED]", masked)
        masked = NATIONAL_ID_PATTERN.sub("[REDACTED_NATIONAL_ID]", masked)
        masked = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", masked)
        return PHONE_PATTERN.sub("[REDACTED_PHONE]", masked)


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a standard LogRecord with request context and optional metrics."""
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "service": service_name_ctx.get(),
            "logger": record.name,
            "request_id": request_id_ctx.get(),
            "correlation_id": correlation_id_ctx.get(),
            "tenant_slug": tenant_slug_ctx.get(),
            "message": LogRedactor.redact(record.getMessage()),
        }
        for field in ("operation", "duration_ms", "status_code", "error_class"):
            val = getattr(record, field, None)
            if val is not None:
                payload[field] = val
        if record.exc_info:
            payload["exception"] = LogRedactor.redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class LoggingConfigurator:
    """Configures root application logging once during startup."""

    @staticmethod
    def configure(level: str = "INFO", service_name: str = "omniclinic-ai-backend") -> None:
        """Attach JsonLogFormatter to the root logger."""
        service_name_ctx.set(service_name)
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        root_logger = logging.getLogger()
        root_logger.handlers.clear()
        root_logger.addHandler(handler)
        root_logger.setLevel(level.upper())
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
