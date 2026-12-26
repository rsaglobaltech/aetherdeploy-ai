"""Instrumentación OpenTelemetry para AetherDeploy.

Configuración::

    AETHER_OTEL_ENABLED=true
    AETHER_OTEL_ENDPOINT=http://localhost:4317   # OTLP gRPC; with a path, OTLP HTTP

Compatible con Langfuse (exporta via OTLP).
"""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

_LOGGER_NAME = "aetherdeploy"
_MAX_FIELD_CHARS = 4000
_OTEL_TIMEOUT = 3  # seconds a destination that does not answer can hold the end of a command
_SECRET_KEYS = re.compile(r"(secret|token|password|credential|access_key|api_key)", re.I)
_AWS_ACCESS_KEY_RE = re.compile(r"A(KIA|SIA)[0-9A-Z]{16}")


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "structured", None)
        if isinstance(extra, dict):
            payload.update(_sanitize(extra))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(
    log_file: str | None = None,
    level: str | None = None,
    to_stderr: bool | None = None,
) -> Path:
    """Configura logging estructurado JSONL para el sistema agéntico.

    Por defecto escribe en ``.aetherdeploy/logs/agent.jsonl`` y no usa stderr,
    para no contaminar el stream JSON que consume la UI.
    """
    log_level = (level or os.environ.get("AETHER_LOG_LEVEL") or "INFO").upper()
    target = Path(log_file or os.environ.get("AETHER_LOG_FILE") or ".aetherdeploy/logs/agent.jsonl")
    target.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(getattr(logging, log_level, logging.INFO))
    logger.propagate = False
    logger.handlers.clear()

    formatter = _JsonFormatter()
    file_handler = logging.FileHandler(target, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stderr_enabled = (
        to_stderr
        if to_stderr is not None
        else os.environ.get("AETHER_LOG_TO_STDERR", "").lower() in {"1", "true", "yes"}
    )
    if stderr_enabled:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

    log_event("logging.configured", level=log_level, log_file=str(target), stderr=stderr_enabled)
    return target


def get_logger() -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME)
    if not logger.handlers:
        setup_logging()
    return logger


def log_event(event_name: str, level: str = "INFO", **fields: Any) -> None:
    """Escribe un evento estructurado saneado."""
    logger = get_logger()
    logger.log(
        getattr(logging, level.upper(), logging.INFO),
        event_name,
        extra={"structured": {"event": event_name, **fields}},
    )


def _sanitize(value: Any, key: str = "") -> Any:
    if _SECRET_KEYS.search(key):
        return "[REDACTED]"
    if dataclasses.is_dataclass(value):
        return _sanitize(dataclasses.asdict(value), key)
    if isinstance(value, dict):
        return {str(k): _sanitize(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_sanitize(item, key) for item in value]
    if isinstance(value, str):
        redacted = _AWS_ACCESS_KEY_RE.sub("[REDACTED_AWS_ACCESS_KEY]", value)
        for env_key, env_value in os.environ.items():
            if (_SECRET_KEYS.search(env_key) or env_key == "AETHER_ALERT_EMAIL") and len(env_value.strip()) >= 4:
                redacted = redacted.replace(env_value.strip(), "[REDACTED]")
        if len(redacted) > _MAX_FIELD_CHARS:
            return f"{redacted[:_MAX_FIELD_CHARS]}...[truncated {len(redacted) - _MAX_FIELD_CHARS} chars]"
        return redacted
    return value


def _state_summary(state: dict) -> dict:
    return {
        "current_step": state.get("current_step"),
        "project_path": state.get("project_path"),
        "github_url": state.get("github_url"),
        "target_environments": state.get("target_environments"),
        "preferred_provider": state.get("preferred_provider"),
        "dry_run": state.get("dry_run"),
        "has_project_analysis": state.get("project_analysis") is not None,
        "has_architecture_proposal": state.get("architecture_proposal") is not None,
        "has_deployment_result": state.get("deployment_result") is not None,
        "user_approved": state.get("user_approved"),
        "promoted_to_prod": state.get("promoted_to_prod"),
        "errors": state.get("errors", []),
        "last_message": (state.get("messages") or [{}])[-1],
    }


def _output_summary(output: dict) -> dict:
    return {
        "current_step": output.get("current_step"),
        "errors": output.get("errors", []),
        "messages_added": len(output.get("messages", [])),
        "project_analysis": output.get("project_analysis"),
        "architecture_proposal": output.get("architecture_proposal"),
        "deployment_result": output.get("deployment_result"),
        "terraform_config_keys": list((output.get("terraform_configs") or {}).keys()),
    }


def setup_otel(endpoint: str = "http://localhost:4317", service_name: str = "aetherdeploy") -> bool:
    """Sends the traces to ``endpoint``. False when OpenTelemetry is not installed.

    An address with a path (``https://…/v1/traces``) is OTLP over HTTP; without it, gRPC.
    """
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        if urlsplit(endpoint).path.strip("/"):
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        else:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    except ImportError:
        return False

    # A destination that is off must neither fail a deployment nor fill its output.
    logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, timeout=_OTEL_TIMEOUT)))
    trace.set_tracer_provider(provider)
    return True


def start_tracing() -> str | None:
    """Turns the traces on if the person asked for them. Says what is missing, if anything."""
    from .config import get_config
    config = get_config()
    if not config.otel_enabled or setup_otel(config.otel_endpoint):
        return None
    return ("AETHER_OTEL_ENABLED is on, but OpenTelemetry is not installed, so no trace is sent. "
            "Install it with: pip install 'aetherdeploy[otel]'")


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Any]:
    """A step of the trace. What fails inside is written without its secrets."""
    try:
        from opentelemetry import trace
        from opentelemetry.trace import Status, StatusCode
    except ImportError:
        yield _NoopSpan()
        return
    # By default OpenTelemetry copies the error and its stack as they are.
    with trace.get_tracer("aetherdeploy").start_as_current_span(
            name, attributes=_sanitize(attributes), record_exception=False, set_status_on_exception=False) as current:
        try:
            yield current
        except Exception as exc:
            told = _sanitize(str(exc))
            current.add_event("exception", {"exception.type": type(exc).__name__, "exception.message": told})
            current.set_status(Status(StatusCode.ERROR, told))
            raise


def _tell_result(current: Any, result: dict) -> None:
    current.set_attribute("agent.next_step", str(result.get("current_step") or ""))
    errors = [_sanitize(str(error)) for error in result.get("errors") or []]
    if errors:  # most steps say what failed instead of raising it
        current.set_attribute("agent.errors", errors)


def traced_node(node_fn: Callable) -> Callable:
    """Decorador que envuelve un nodo con logging estructurado y span OTel."""
    async def wrapper(state: dict) -> dict:
        start = time.perf_counter()
        node_name = node_fn.__name__
        log_event(
            "agent.node.start",
            node=node_name,
            input=_state_summary(state),
            decision_trace=(
                "Inicio del nodo. Se registra el estado observable de entrada; "
                "no se registran cadenas de pensamiento internas."
            ),
        )
        try:
            with span(node_name, **{
                "agent.step": str(state.get("current_step") or ""),
                "agent.project": str(state.get("project_path") or ""),
                "agent.provider": str(state.get("preferred_provider") or ""),
            }) as current:
                result = await node_fn(state)
                _tell_result(current, result)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            log_event(
                "agent.node.error",
                level="ERROR",
                node=node_name,
                duration_ms=duration_ms,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise

        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        log_event(
            "agent.node.end",
            node=node_name,
            duration_ms=duration_ms,
            output=_output_summary(result),
            decision_trace=(
                f"Nodo completado. Siguiente paso observable: {result.get('current_step', '')}."
            ),
        )
        return result
    wrapper.__name__ = node_fn.__name__
    return wrapper


def get_tracer(name: str = "aetherdeploy") -> Any:
    """Retorna el tracer activo o un tracer noop si OTel no está configurado."""
    try:
        from opentelemetry import trace
        return trace.get_tracer(name)
    except ImportError:
        return _NoopTracer()


class _NoopTracer:
    """Tracer no-operativo cuando OpenTelemetry no está disponible."""
    def start_as_current_span(self, name: str, **_):
        return _NoopSpan()


class _NoopSpan:
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def set_attribute(self, *_): pass
