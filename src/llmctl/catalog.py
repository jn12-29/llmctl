"""Compile a deployment TOML into launch plans. All paths use its parent directory."""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Plan:
    source: Path
    service: str
    profile: str
    engine: str
    alias: str
    runtime: Path
    port: int
    context: int
    command: list[str]
    files: list[Path]
    ssh_host: str = ""
    tunnel: bool = False
    auth: bool = False

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def label(self):
        parts = [self.alias, self.engine, f"{self.context:,} tokens", f"port {self.port}"]
        if self.tunnel:
            parts.append(f"SSH to {self.ssh_host}")
        return "  |  ".join(parts)

    @property
    def logs(self):
        return self.source.parent / "logs" / self.service

    def check_files(self):
        for path in [Path(self.command[0]), *self.files]:
            if not path.is_file():
                raise FileNotFoundError(f"Missing service file: {path}")


def llama(source, service, name, data):
    root = source.parent
    runtime = root / data["runtime"]
    files = [root / data["model"]]
    alias = data.get("alias", service)
    port, context = data["port"], data["context"]
    command = [
        str(runtime / "llama-server.exe"),
        "--model",
        str(files[0]),
        "--alias",
        alias,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--ctx-size",
        str(context),
    ]
    for key, flag in [("draft", "--model-draft"), ("key", "--api-key-file")]:
        if data.get(key):
            files.append(root / data[key])
            command += [flag, str(files[-1])]
    if "draft_tokens" in data:
        command += ["--spec-draft-n-max", str(data["draft_tokens"])]
    extra = data.get("args", [])
    managed = {
        "--model",
        "--alias",
        "--host",
        "--port",
        "--ctx-size",
        "--api-key-file",
        "--model-draft",
        "--spec-draft-n-max",
    }
    if not isinstance(extra, list) or not all(isinstance(arg, str) for arg in extra):
        raise ValueError("args must be an array of strings")
    if any(arg.split("=")[0] in managed for arg in extra):
        raise ValueError("Use the dedicated settings for managed llama.cpp options.")
    command += extra
    return Plan(
        source,
        service,
        name,
        "llama.cpp",
        alias,
        runtime,
        port,
        context,
        command,
        files,
        auth=bool(data.get("key")),
    )


def basalt(source, service, name, data):
    runtime = source.parent / data["runtime"]
    config = source.parent / data["config"]
    settings = json.loads(config.read_text(encoding="utf-8"))
    spec = settings["models"][0]
    if settings["server"]["host"] != "127.0.0.1":
        raise ValueError(f"{config} must bind to 127.0.0.1")
    command = [str(runtime / "bin/basalt.exe"), "serve", "--config", str(config)]
    return Plan(
        source,
        service,
        name,
        "basalt",
        spec["alias"],
        runtime,
        settings["server"]["port"],
        spec["max-context"],
        command,
        [config, (config.parent / spec["model"]).resolve()],
    )


BUILDERS = {"llama.cpp": llama, "basalt": basalt}


class Catalog:
    def __init__(self, path):
        self.path = Path(path).resolve()
        data = tomllib.loads(self.path.read_text(encoding="utf-8"))
        self.tasks = data.get("tasks", {})
        self.services = data["services"]
        self.plans = {}
        for service, settings in self.services.items():
            if not re.fullmatch(r"[A-Za-z0-9_-]+", service):
                raise ValueError(f"Invalid service ID: {service}")
            names = {"default": {}, **settings.get("profiles", {})}
            self.plans[service] = {name: self.resolve(service, name) for name in names}
        if not self.plans:
            raise ValueError("No services configured.")

    def resolve(self, service, name="default", **overrides):
        if service not in self.services:
            raise ValueError(
                f"Unknown service '{service}'. Choose from: {', '.join(self.services)}"
            )
        settings = self.services[service]
        profiles = {"default": {}, **settings.get("profiles", {})}
        if name not in profiles:
            raise ValueError(f"Unknown profile '{name}'. Choose from: {', '.join(profiles)}")
        data = settings | profiles[name] | overrides
        if overrides and data["engine"] != "llama.cpp":
            raise ValueError("Use a Basalt config profile to change engine settings.")
        plan = BUILDERS[data["engine"]](self.path, service, name, data)
        plan.ssh_host = settings.get("ssh_host", "")
        plan.tunnel = data.get("tunnel", False)
        if not 0 < plan.port <= 65535 or plan.context <= 0:
            raise ValueError(f"Invalid port or context for {service}/{name}.")
        if plan.tunnel and (not plan.ssh_host or plan.port != settings.get("port", plan.port)):
            raise ValueError("SSH forwarding needs ssh_host and the service's default port.")
        return plan

    def default(self, service):
        if service not in self.plans:
            raise ValueError(f"Unknown service '{service}'. See list.")
        return self.plans[service]["default"]
