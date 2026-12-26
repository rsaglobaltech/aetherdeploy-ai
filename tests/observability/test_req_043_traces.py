"""REQ-043 — Se puede seguir lo que hizo un despliegue: the real command, and a destination that reads what arrives."""
from __future__ import annotations

import gzip
import os
import subprocess
import sys
import threading
import time
from concurrent import futures
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from aetherdeploy.observability import start_tracing

KEY = "sk-live-0123456789"
# The model is not there: every step that asks it falls back, as on a computer without Ollama.
QUIET = {"AETHER_LLM_BASE_URL": "http://127.0.0.1:9", "AETHER_STATE_BACKEND": "local"}


class Destination:
    """What a tracing service receives."""

    def __init__(self) -> None:
        self.raw: list[bytes] = []

    def take(self, body: bytes) -> bytes:
        self.raw.append(body)
        return b""

    @property
    def spans(self) -> list:
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
        return [span for body in self.raw for resource in ExportTraceServiceRequest.FromString(body).resource_spans
                for scope in resource.scope_spans for span in scope.spans]


@pytest.fixture
def http():
    destination = Destination()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 — the name http.server asks for
            body = self.rfile.read(int(self.headers["Content-Length"]))
            destination.take(gzip.decompress(body) if self.headers.get("Content-Encoding") == "gzip" else body)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    destination.address = f"http://127.0.0.1:{server.server_port}/v1/traces"
    yield destination
    server.shutdown()
    server.server_close()


@pytest.fixture
def grpc():
    import grpc as grpc_lib
    destination = Destination()
    server = grpc_lib.server(futures.ThreadPoolExecutor(1))
    export = grpc_lib.unary_unary_rpc_method_handler(lambda body, context: destination.take(body))
    server.add_generic_rpc_handlers((grpc_lib.method_handlers_generic_handler(
        "opentelemetry.proto.collector.trace.v1.TraceService", {"Export": export}),))
    destination.address = f"http://127.0.0.1:{server.add_insecure_port('127.0.0.1:0')}"
    server.start()
    yield destination
    server.stop(None)


def run(project, code: str = "", **env) -> subprocess.CompletedProcess:
    """The real command in its own process, because a trace is sent when it ends."""
    args = ["deploy", "deploy it", "--env", "feature", "--dry-run", "--non-interactive", "-p", str(project)]
    program = f"import sys\n{code}\nfrom aetherdeploy.cli import app\nsys.argv = ['aetherdeploy', *{args!r}]\napp()"
    return subprocess.run([sys.executable, "-c", program], cwd=project, capture_output=True, text=True, encoding="utf-8",
                          timeout=90, env={**os.environ, **QUIET, "PYTHONIOENCODING": "utf-8", **env})


@pytest.mark.parametrize("protocol", ["http", "grpc"])
def test_scn_043a_one_trace_with_every_step(sample_node_project, protocol, request):
    """REQ-043 SCN-043a — Trazas activadas"""
    destination = request.getfixturevalue(protocol)
    done = run(sample_node_project, AETHER_OTEL_ENABLED="true", AETHER_OTEL_ENDPOINT=destination.address)
    assert done.returncode == 0, done.stdout + done.stderr
    spans = destination.spans
    names = [span.name for span in spans]
    assert {"deployment", "analysis_node", "proposal_node", "execution_node"} <= set(names)
    assert len({span.trace_id for span in spans}) == 1, "one deployment, one trace"
    root = next(span for span in spans if span.name == "deployment")
    assert all(span.parent_span_id == root.span_id for span in spans if span is not root)


def test_scn_043a_nothing_leaves_unless_asked(sample_node_project, http):
    """REQ-043 SCN-043a"""
    done = run(sample_node_project, AETHER_OTEL_ENABLED="false", AETHER_OTEL_ENDPOINT=http.address)
    assert done.returncode == 0 and http.raw == []


FAILS = """
import aetherdeploy.observability as observability
real = observability.traced_node
def broken(node):
    if node.__name__ != "analysis_node":
        return real(node)
    async def analysis_node(state):
        {what}
    return real(analysis_node)
observability.traced_node = broken
"""


@pytest.mark.parametrize("what", [
    f'raise RuntimeError("refused with {KEY}")',
    f'return {{"current_step": "error", "errors": ["refused with {KEY}"], "messages": []}}',
], ids=["raises", "returns"])
def test_scn_043b_no_secret_in_a_trace(sample_node_project, http, what):
    """REQ-043 SCN-043b — Un secreto en una traza"""
    done = run(sample_node_project, FAILS.replace("{what}", what), AETHER_OTEL_ENABLED="true",
               AETHER_OTEL_ENDPOINT=http.address, PAYMENTS_API_KEY=KEY)
    assert done.returncode != 0
    sent = b"".join(http.raw)
    assert b"refused with [REDACTED]" in sent, "the failure is there"
    assert KEY.encode() not in sent, "and its key is not"


@pytest.mark.parametrize("path", ["", "/v1/traces"], ids=["grpc", "http"])
def test_scn_043c_the_destination_is_off(sample_node_project, path):
    """REQ-043 SCN-043c — El destino no responde"""
    start = time.monotonic()
    done = run(sample_node_project, AETHER_OTEL_ENABLED="true", AETHER_OTEL_ENDPOINT=f"http://127.0.0.1:9{path}")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Traceback" not in done.stderr and "opentelemetry" not in done.stderr
    assert time.monotonic() - start < 45


def test_scn_043d_it_says_what_to_install(sample_node_project):
    """REQ-043 SCN-043d — Faltan las dependencias"""
    without = "sys.modules['opentelemetry'] = None"
    done = run(sample_node_project, without, AETHER_OTEL_ENABLED="true")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "pip install 'aetherdeploy[otel]'" in done.stderr and "aetherdeploy[otel]" not in done.stdout
    assert "aetherdeploy[otel]" not in run(sample_node_project, without, AETHER_OTEL_ENABLED="false").stderr


def test_scn_043d_off_by_default(monkeypatch, tmp_path):
    """REQ-043 SCN-043d"""
    import aetherdeploy.config as config
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AETHER_OTEL_ENABLED", raising=False)
    monkeypatch.setattr(config, "_config", None)
    assert start_tracing() is None
