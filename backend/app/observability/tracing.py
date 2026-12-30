"""OpenTelemetry distributed tracing setup with PII-safe span instrumentation."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.trace import Span, Status, StatusCode, Tracer

logger = logging.getLogger(__name__)


class TracingConfigurator:
    """Configures OpenTelemetry TracerProvider once without requiring external collectors."""

    _configured: bool = False
    _provider: TracerProvider | None = None

    @classmethod
    def configure(
        cls,
        service_name: str = "omniclinic-ai-backend",
        otlp_endpoint: str = "",
        extra_exporter: SpanExporter | None = None,
    ) -> TracerProvider:
        """Initialize TracerProvider with optional OTLP HTTP exporter or test exporter."""
        if cls._provider is None:
            resource = Resource.create({"service.name": service_name})
            provider = TracerProvider(resource=resource)
            if otlp_endpoint.strip():
                cls._attach_otlp_exporter(provider, otlp_endpoint.strip())
            trace.set_tracer_provider(provider)
            cls._provider = provider
            cls._configured = True

        if extra_exporter is not None and cls._provider is not None:
            cls._provider.add_span_processor(BatchSpanProcessor(extra_exporter))
        return cls._provider

    @staticmethod
    def _attach_otlp_exporter(provider: TracerProvider, endpoint: str) -> None:
        """Attach optional OTLP HTTP exporter if package is installed."""
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
            logger.info("OpenTelemetry OTLP exporter enabled.")
        except ImportError:
            logger.warning(
                "OTEL_EXPORTER_OTLP_ENDPOINT is set, but opentelemetry-exporter-otlp-proto-http "
                "is not installed; spans remain local."
            )

    @classmethod
    def shutdown(cls) -> None:
        """Flush any buffered spans cleanly on application shutdown."""
        if cls._provider is not None:
            cls._provider.force_flush(timeout_millis=2000)


def get_tracer(name: str = "omniclinic") -> Tracer:
    """Return an OpenTelemetry Tracer scoped to a module or subsystem."""
    return trace.get_tracer(name)


@contextmanager
def traced_span(
    name: str,
    *,
    tracer_name: str = "omniclinic",
    attributes: dict[str, str | int | float | bool] | None = None,
) -> Iterator[Span]:
    """Create a span recording non-PII attributes and clean error classification."""
    tracer = get_tracer(tracer_name)
    with tracer.start_as_current_span(name) as span:
        if attributes:
            for key, value in attributes.items():
                span.set_attribute(key, value)
        try:
            yield span
        except Exception as exc:
            span.set_attribute("error.type", type(exc).__name__)
            span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise


def safe_span_attributes(**kwargs: Any) -> dict[str, str | int | float | bool]:
    """Filter span attributes to primitive non-None values suitable for OpenTelemetry."""
    cleaned: dict[str, str | int | float | bool] = {}
    for key, value in kwargs.items():
        if isinstance(value, (str, int, float, bool)):
            cleaned[key] = value
    return cleaned
