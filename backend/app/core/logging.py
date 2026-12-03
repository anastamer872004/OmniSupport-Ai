"""Structured JSON logging with correlation ID propagation and PII redaction."""

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="-")

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_PATTERN = re.compile(r"(?:\+?\d[\d\s\-]{8,14}\d)")
SECRET_PATTERN = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|token|secret|password)\s*[:=]\s*\S+"
)
TELEGRAM_BOT_URL_PATTERN = re.compile(r"/bot\d+:[A-Za-z0-9_-]+")


class LogRedactor:
    """Redacts sensitive credentials and customer PII before log emission."""

    @staticmethod
    def redact(text: str) -> str:
        """Replace Telegram bot URLs, secret params, emails, and phone numbers."""
        masked = TELEGRAM_BOT_URL_PATTERN.sub("/bot[REDACTED_TOKEN]", text)
        masked = SECRET_PATTERN.sub(r"\1=[REDACTED]", masked)
        masked = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", masked)
        return PHONE_PATTERN.sub("[REDACTED_PHONE]", masked)


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a standard LogRecord into structured JSON."""
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": correlation_id_ctx.get(),
            "message": LogRedactor.redact(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = LogRedactor.redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class LoggingConfigurator:
    """Configures root application logging once during startup."""

    @staticmethod
    def configure(level: str = "INFO") -> None:
        """Attach JsonLogFormatter to the root logger."""
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        root_logger = logging.getLogger()
        root_logger.handlers.clear()
        root_logger.addHandler(handler)
        root_logger.setLevel(level.upper())
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
