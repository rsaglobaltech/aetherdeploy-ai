from __future__ import annotations

from pathlib import Path

import yaml

from ..emulator import Emulator, project_id
from ..models import ArchitectureProposal, ProjectAnalysis
from .builder import detect_dockerfile

# Imágenes base por lenguaje/framework
_BASE_IMAGES = {
    "node.js": "node:20-alpine",
    "typescript": "node:20-alpine",
    "python": "python:3.11-slim",
    "java": "maven:3.9-eclipse-temurin-21-alpine",
    "kotlin": "maven:3.9-eclipse-temurin-21-alpine",
    "go": "golang:1.22-alpine",
}

# Dockerfile que se genera para un proyecto que no trae el suyo.
GENERATED_DOCKERFILE = ".aetherdeploy/local/Dockerfile"
# Lo que no entra en esa imagen: secretos, historial y dependencias de esta máquina.
GENERATED_DOCKERIGNORE = "\n".join([
    ".git", ".aetherdeploy", "**/node_modules", "**/.venv", "**/venv", "**/__pycache__", "**/.env", "**/.env.*", "target", "",
])


def app_port(analysis: ProjectAnalysis) -> int:
    return (analysis.exposed_ports or [8080])[0]


class DockerComposer:
    """Genera docker-compose.yml infiriendo servicios auxiliares del ProjectAnalysis."""

    def generate(
        self,
        analysis: ProjectAnalysis,
        proposal: ArchitectureProposal,
        project_path: Path | None = None,
        emulator: Emulator | None = None,
    ) -> str:
        """Con ``emulator``, la aplicación comparte su red y sus credenciales."""
        services: dict = {}

        # Servicio principal de la aplicación
        services["app"] = self._app_service(analysis, project_path)

        # Servicios auxiliares inferidos de las dependencias
        hints = set(analysis.infrastructure_hints)
        deps = set(analysis.dependencies)

        if "has-database" in hints or self._has_db_dep(deps):
            services["db"] = self._postgres_service()
            # Inyectar variables de conexión individuales (compatibles con Spring Boot / JDBC)
            services["app"].setdefault("environment", [])
            services["app"]["environment"].extend([
                "DATABASE_URL=postgresql://app:app@db:5432/app",
                "DB_HOST=db",
                "DB_PORT=5432",
                "DB_NAME=app",
                "DB_USER=app",
                "DB_PASSWORD=app",
            ])
            services["app"].setdefault("depends_on", {})["db"] = {"condition": "service_healthy"}

        if "has-cache" in hints or any(d in deps for d in ("redis", "aioredis", "ioredis", "bull", "bullmq")):
            services["cache"] = self._redis_service()
            services["app"].setdefault("environment", [])
            services["app"]["environment"].append("REDIS_URL=redis://cache:6379")
            services["app"].setdefault("depends_on", {})["cache"] = {"condition": "service_healthy"}

        if emulator:
            self._connect_to_emulator(services, analysis, proposal, emulator)

        compose = {
            **({"name": project_id(project_path)} if project_path else {}),
            "services": services,
            "networks": {"app-net": {"driver": "bridge"}},
        }

        if "db" in services:
            compose["volumes"] = {"postgres-data": {}}

        return yaml.dump(compose, default_flow_style=False, sort_keys=False, allow_unicode=True)

    def _app_service(self, analysis: ProjectAnalysis, project_path: Path | None) -> dict:
        port = app_port(analysis)
        root = project_path.resolve() if project_path else Path("..")
        svc: dict = {
            "networks": ["app-net"],
            "ports": [f"127.0.0.1:{port}:{port}"],
            "environment": [f"PORT={port}"],
        }

        dockerfile = detect_dockerfile(root) if project_path else None
        if dockerfile or (not project_path and analysis.has_dockerfile):
            relative = dockerfile.relative_to(root).as_posix() if dockerfile else "Dockerfile"
            svc["build"] = {"context": str(root), "dockerfile": relative}
            return svc

        # Sin Dockerfile se usa uno generado: copia el proyecto en la imagen e
        # instala allí las dependencias, sin escribir en la carpeta de la persona.
        svc["image"] = f"{project_id(root)}-app"
        svc["build"] = {"context": str(root), "dockerfile": GENERATED_DOCKERFILE}
        svc["command"] = self._default_command(analysis, port, project_path)
        if project_path and (root / ".env").is_file():
            svc["env_file"] = [str(root / ".env")]
        return svc

    def _connect_to_emulator(self, services: dict, analysis, proposal, emulator: Emulator) -> None:
        app = services["app"]
        settings = emulator.app_settings(proposal.region)
        services["emulator"] = emulator.service(app_port(analysis))
        for key in ("networks", "ports"):
            del app[key]
        app["network_mode"] = settings["network_mode"]
        app["environment"] = [*app["environment"], *settings["environment"]]
        app["env_file"] = [*app.get("env_file", []), *settings["env_file"]]
        app["volumes"] = settings["volumes"]
        app.setdefault("depends_on", {})["emulator"] = {"condition": "service_started"}

    def generate_dockerfile(self, analysis: ProjectAnalysis, project_path: Path) -> str:
        """Dockerfile para un proyecto que no trae el suyo."""
        base = _BASE_IMAGES.get(analysis.primary_language.lower(), "alpine:latest")
        return "\n".join([
            f"FROM {base}", "WORKDIR /app", "COPY . .",
            *(f"RUN {step}" for step in self._install_steps(analysis, project_path)), "",
        ])

    def _install_steps(self, analysis: ProjectAnalysis, path: Path) -> list[str]:
        lang = analysis.primary_language.lower()
        if lang in ("node.js", "typescript"):
            if (path / "pnpm-lock.yaml").exists():
                return ["corepack enable && pnpm install --frozen-lockfile", "pnpm run --if-present build"]
            if (path / "yarn.lock").exists():
                return ["corepack enable && yarn install", "npm run build --if-present"]
            install = "npm ci" if (path / "package-lock.json").exists() else "npm install"
            return [install, "npm run build --if-present"]
        if lang == "python":
            steps = []
            if (path / "requirements.txt").exists():
                steps.append("pip install --no-cache-dir -r requirements.txt")
            elif (path / "pyproject.toml").exists():
                steps.append("pip install --no-cache-dir .")
            if self._is_fastapi(analysis):
                steps.append("pip install --no-cache-dir uvicorn")
            return steps
        if lang == "go":
            return ["go mod download"]
        if lang in ("java", "kotlin") and (path / "pom.xml").exists():
            return ["mvn -q -B -DskipTests package"]
        return []

    def _postgres_service(self) -> dict:
        return {
            "image": "postgres:16-alpine",
            "environment": [
                "POSTGRES_USER=app",
                "POSTGRES_PASSWORD=app",
                "POSTGRES_DB=app",
            ],
            "volumes": ["postgres-data:/var/lib/postgresql/data"],
            "networks": ["app-net"],
            "healthcheck": {
                "test": ["CMD-SHELL", "pg_isready -U app"],
                "interval": "10s",
                "timeout": "5s",
                "retries": 5,
            },
        }

    def _redis_service(self) -> dict:
        return {
            "image": "redis:7-alpine",
            "networks": ["app-net"],
            "healthcheck": {
                "test": ["CMD", "redis-cli", "ping"],
                "interval": "10s",
                "timeout": "5s",
                "retries": 5,
            },
        }

    def _default_command(self, analysis: ProjectAnalysis, port: int, path: Path | None) -> str:
        lang = analysis.primary_language.lower()
        fw = (analysis.frameworks[0].lower() if analysis.frameworks else "").lower()
        if lang in ("node.js", "typescript"):
            return "npm start"
        if self._is_fastapi(analysis):
            return f"uvicorn {self._fastapi_module(path)}:app --host 0.0.0.0 --port {port}"
        if "django" in fw:
            return f"python manage.py runserver 0.0.0.0:{port}"
        if "flask" in fw:
            return f"flask run --host=0.0.0.0 --port={port}"
        if lang == "python":
            return "python main.py"
        if lang == "go":
            return "go run ."
        if lang == "java" or lang == "kotlin":
            # Maven wrapper preferred, fallback to mvn
            return "sh -c 'if [ -f mvnw ]; then ./mvnw spring-boot:run -q; elif [ -f pom.xml ]; then mvn spring-boot:run -q; else java -jar target/*.jar; fi'"
        return "sh -c 'echo Start command not detected'"

    @staticmethod
    def _is_fastapi(analysis: ProjectAnalysis) -> bool:
        framework = analysis.frameworks[0].lower() if analysis.frameworks else ""
        return "fastapi" in framework or "uvicorn" in framework

    @staticmethod
    def _fastapi_module(path: Path | None) -> str:
        for name in ("main.py", "app/main.py", "src/main.py", "app.py", "server.py", "asgi.py"):
            if path and (path / name).is_file():
                return name.removesuffix(".py").replace("/", ".")
        return "main"

    def _has_db_dep(self, deps: set[str]) -> bool:
        db_deps = {"psycopg2", "psycopg", "pg", "mysql2", "mongoose", "sequelize", "prisma",
                   "sqlalchemy", "tortoise", "django", "typeorm", "drizzle-orm"}
        return bool(db_deps.intersection(deps))
