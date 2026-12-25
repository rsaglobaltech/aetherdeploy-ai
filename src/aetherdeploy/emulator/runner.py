"""One AWS Emulator per local project, and the only AWS a local deployment sees.

The emulator keeps its resources in memory: stopping it loses them, so every
local deployment starts from an empty one. It is not a security test: it does
not evaluate permissions as AWS does.
"""
from __future__ import annotations

import asyncio
import configparser
import hashlib
import os
import re
import shutil
import socket
import ssl
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

SERVICE = "emulator"
IMAGE = "aetherdeploy-aws-emulator"
_BUILD_CONTEXT = Path(__file__).parent
_PORTS = range(9297, 9397)
_CONTAINER_HOME = "/home/emulator"
# Where the application's container reads the emulator's certificate.
_APP_CERTIFICATES = "/aws-emulator"
# Terraform settings that only say where to keep or find its plugins.
_TERRAFORM_SETTINGS = {"TF_PLUGIN_CACHE_DIR", "TF_CLI_CONFIG_FILE"}


class EmulatorError(RuntimeError):
    """AWS Emulator cannot be used, so nothing may be deployed locally."""


def project_id(project_path: Path) -> str:
    """A name for the project's containers: two folders never share it."""
    path = project_path.resolve()
    slug = re.sub(r"[^a-z0-9]+", "-", path.name.lower()).strip("-")[:30] or "app"
    return f"aetherdeploy-{slug}-{hashlib.sha256(str(path).encode()).hexdigest()[:8]}"


def port_is_busy(port: int) -> bool:
    """True when something on this machine already listens on the port."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as client:
                client.settimeout(0.5)
                if client.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            continue  # this machine has no IPv6
    return False


@dataclass(frozen=True)
class Emulator:
    """The emulator of one project: its port and the files it writes."""

    home: Path
    port: int

    @property
    def root(self) -> Path:
        return self.home / ".aws" / "emulator"

    @property
    def files(self) -> Path:
        return self.root / str(self.port)

    @property
    def credentials(self) -> Path:
        return self.files / "emulator_credentials"

    @property
    def certificate(self) -> Path:
        return self.files / "ca.pem"

    @property
    def app_files(self) -> Path:
        """The only folder the application's container sees."""
        return self.home / "app"

    @property
    def app_env_file(self) -> Path:
        return self.home / "app.env"

    @property
    def url(self) -> str:
        return f"https://127.0.0.1:{self.port}"

    def prepare(self) -> None:
        """Leaves no file of an earlier emulator that could pass for this one's."""
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)
        self.app_files.mkdir(exist_ok=True)
        self.app_env_file.write_text("", encoding="utf-8")

    def service(self, app_port: int) -> dict:
        """The Compose service. It publishes the application's port too, because
        the application shares its network to reach it as ``localhost``, the
        only name its certificate accepts."""
        telemetry = "on" if os.environ.get("AETHER_EMULATOR_TELEMETRY", "").lower() == "on" else "off"
        service = {
            "image": IMAGE,
            "build": {"context": str(_BUILD_CONTEXT)},
            "command": ["-p", str(self.port), "--telemetry", telemetry],
            "ports": [f"127.0.0.1:{self.port}:{self.port}", f"127.0.0.1:{app_port}:{app_port}"],
            "volumes": [f"{self.root}:{_CONTAINER_HOME}/.aws/emulator"],
            "mem_limit": "2g",
            "memswap_limit": "2g",
            "networks": ["app-net"],
        }
        if sys.platform.startswith("linux"):
            service["user"] = f"{os.getuid()}:{os.getgid()}"
        return service

    def app_settings(self, region: str) -> dict:
        """What the application's container needs so its AWS calls stay here."""
        certificate = f"{_APP_CERTIFICATES}/ca.pem"
        return {
            "network_mode": f"service:{SERVICE}",
            "env_file": [str(self.app_env_file)],
            "environment": [
                f"AWS_ENDPOINT_URL=https://localhost:{self.port}",
                f"AWS_REGION={region}",
                f"AWS_DEFAULT_REGION={region}",
                "AWS_SESSION_TOKEN=",
                "AWS_EC2_METADATA_DISABLED=true",
                f"AWS_CA_BUNDLE={certificate}",
                f"NODE_EXTRA_CA_CERTS={certificate}",
            ],
            "volumes": [f"{self.app_files}:{_APP_CERTIFICATES}:ro"],
        }

    def share_with_app(self) -> None:
        """Hands the application this emulator's keys, which AWS does not accept,
        and a certificate it can read even when it does not run as root."""
        parser = configparser.ConfigParser()
        parser.read(self.credentials)
        try:
            keys = parser["default"]
            text = (f"AWS_ACCESS_KEY_ID={keys['aws_access_key_id']}\n"
                    f"AWS_SECRET_ACCESS_KEY={keys['aws_secret_access_key']}\n")
        except KeyError as exc:
            raise EmulatorError("AWS Emulator did not write its credentials") from exc
        self.app_env_file.write_text(text, encoding="utf-8")
        certificate = self.app_files / "ca.pem"
        shutil.copyfile(self.certificate, certificate)
        certificate.chmod(0o644)
        self.app_files.chmod(0o755)

    def terraform_environment(self, region: str) -> dict[str, str]:
        """This process's environment without any AWS or Terraform setting of
        the person, plus the emulator's address, certificate and keys."""
        clean = {
            key: value for key, value in os.environ.items()
            if not key.startswith("AWS_") and (not key.startswith("TF_") or key in _TERRAFORM_SETTINGS)
        }
        config = self.home / "aws-config"
        config.write_text("", encoding="utf-8")  # its own paths are the container's
        return {
            **clean,
            "AWS_ENDPOINT_URL": self.url,
            "AWS_CA_BUNDLE": str(self.certificate),
            "AWS_SHARED_CREDENTIALS_FILE": str(self.credentials),
            "AWS_CONFIG_FILE": str(config),
            "AWS_EC2_METADATA_DISABLED": "true",
            "AWS_DISABLE_HOST_PREFIX_INJECTION": "true",
            "AWS_REGION": region,
            "AWS_DEFAULT_REGION": region,
        }


def _home(project_path: Path) -> Path:
    return Path.home() / ".aetherdeploy" / "emulators" / project_id(project_path)


def forget(project_path: Path) -> None:
    """Removes the files of a project's emulator, once it has stopped."""
    shutil.rmtree(_home(project_path), ignore_errors=True)


def for_project(project_path: Path, app_port: int) -> Emulator:
    """Chooses a free port for the project's emulator.

    Each project starts looking at its own port, so two that are deployed at
    the same moment do not choose the same one.
    """
    home = _home(project_path)
    first = int(home.name[-8:], 16) % len(_PORTS)
    for port in (*_PORTS[first:], *_PORTS[:first]):
        if port != app_port and not port_is_busy(port):
            return Emulator(home, port)
    raise EmulatorError(f"No free port for AWS Emulator between {_PORTS.start} and {_PORTS.stop - 1}")


async def wait_until_ready(emulator: Emulator, timeout: float = 60) -> None:
    """Waits for a healthy answer signed by the certificate this emulator wrote."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if emulator.certificate.exists() and emulator.credentials.exists():
            try:
                context = ssl.create_default_context(cafile=str(emulator.certificate))
                async with httpx.AsyncClient(verify=context, timeout=5, trust_env=False) as client:
                    if (await client.get(f"{emulator.url}/__admin/health")).status_code == 200:
                        return
            except (httpx.HTTPError, ssl.SSLError, OSError):
                pass  # still starting
        await asyncio.sleep(0.5)
    raise EmulatorError(f"AWS Emulator did not respond at {emulator.url} within {timeout:.0f}s")
