"""First-run setup and incremental deployment changes."""

import os
import platform
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

import psutil
import tomli_w

from . import downloads, processes
from .catalog import Catalog

DEMO = "Qwen/Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf"
BACKENDS = ("auto", "cpu", "cuda", "vulkan")


def download_args(cmd):
    cmd.add_argument("--mirror", help="modelscope, hf, hf-mirror or an HTTPS Hugging Face mirror")
    cmd.add_argument(
        "--revision", help="Repository revision (default: master on ModelScope, main elsewhere)"
    )
    cmd.add_argument(
        "--interface", help="Bind model downloads to a local IP and bypass explicit proxies"
    )
    cmd.add_argument("--doh-url", help="DNS-over-HTTPS URL for model downloads")


def runtime_args(cmd):
    cmd.add_argument("--backend", choices=BACKENDS, help="Windows build (default: auto)")
    cmd.add_argument("--version", help="Pin the official llama.cpp release tag, e.g. b12345")


def register(commands, positive):
    commands.add_parser("doctor", help="Inspect drivers, memory, tools, model files and ports")
    runtime = commands.add_parser("runtime", help="Install a versioned inference runtime")
    install = runtime.add_subparsers(dest="operation", required=True).add_parser("install")
    install.add_argument("engine", choices=["llama.cpp"])
    runtime_args(install)
    model = commands.add_parser("model", help="Copy or download a GGUF into this deployment")
    add = model.add_subparsers(dest="operation", required=True).add_parser("add")
    add.add_argument("source", help="Local GGUF, OWNER/REPO/PATH.gguf or HTTPS URL")
    download_args(add)
    init = commands.add_parser("init", help="Create a deployment and configure its first service")
    init.add_argument("directory", type=Path, nargs="?", help="New deployment directory")
    init.add_argument("--name", help="Service ID (default: chat)")
    service = commands.add_parser("service", help="Extend the current deployment")
    add = service.add_subparsers(dest="operation", required=True).add_parser("add")
    add.add_argument("name", nargs="?", help="New service ID")
    for cmd in (init, add):
        cmd.add_argument("--runtime", type=Path, help="Use an existing runtime directory")
        source = cmd.add_mutually_exclusive_group()
        source.add_argument("--model", help="GGUF path, OWNER/REPO/PATH.gguf or HTTPS URL")
        source.add_argument(
            "--basalt-config", type=Path, help="Use an existing Basalt JSON and --runtime"
        )
        cmd.add_argument("--port", type=positive, help="llama.cpp loopback port (default: 9000)")
        cmd.add_argument("--context", type=positive, help="llama.cpp context (default: 8192)")
        runtime_args(cmd)
        download_args(cmd)


def saved_path():
    return Path(os.environ["APPDATA"]) / "llmctl" / "default-path"


def remember(path):
    saved = saved_path()
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_text(str(path), encoding="utf-8")


def selected_path(explicit):
    if explicit:
        return explicit.resolve()
    saved = saved_path()
    if saved.is_file():
        return Path(saved.read_text(encoding="utf-8").strip())
    return Path.cwd() / "llm.toml"


def ask(prompt, default=""):
    suffix = f" [{default}]" if default else ""
    answer = input(f"{prompt}{suffix}: ").strip().strip('"')
    if answer.lower() == "q":
        raise SystemExit("Cancelled.")
    return answer or str(default)


def relative(path, root):
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else path.as_posix()


def download_options(args, path):
    options = {}
    if path.exists():
        options = tomllib.loads(path.read_text(encoding="utf-8")).get("downloads", {})
    for key in ("mirror", "interface", "doh_url", "revision"):
        if value := getattr(args, key):
            options[key] = value
    return options


def import_model(root, source, args, options, *, copy):
    if args.mirror and source.startswith("https://"):
        raise ValueError(
            "Use OWNER/REPO/FILE.gguf with --mirror, or omit --mirror for a direct URL."
        )
    return downloads.add_model(root, source, options, copy=copy)


def choose_path(prompt, files):
    for i, path in enumerate(files, 1):
        print(f"  {i}. {path}")
    answer = ask(prompt)
    if answer.isdecimal() and 1 <= int(answer) <= len(files):
        return str(files[int(answer) - 1])
    return answer


def llama_settings(root, args, options, interactive):
    source = args.model
    if interactive:
        files = sorted((root / "models").glob("*.gguf"))
        print("Model: enter a local GGUF, OWNER/REPO/FILE.gguf or HTTPS URL.")
        source = choose_path("Model (Enter for Qwen2.5 0.5B Instruct, 491 MB)", files)
        if not source:
            source = DEMO
        if (
            not source.startswith("https://")
            and not Path(source).expanduser().is_file()
            and not args.mirror
        ):
            options["mirror"] = ask(
                "Mirror (modelscope / hf / hf-mirror / HTTPS base)",
                options.get("mirror", "modelscope"),
            )
    port, context = args.port or 9000, args.context or 8192
    runtime = args.runtime
    backend = args.backend
    if interactive:
        if not runtime and not backend and not args.version:
            folders = sorted(
                p.parent for p in (root / "runtimes" / "llama.cpp").glob("*/llama-server.exe")
            )
            folder = choose_path("Runtime folder (Enter to download llama.cpp)", folders)
            if folder:
                runtime = Path(folder)
        if not runtime and not backend:
            backend = ask("Backend (auto / cpu / cuda / vulkan)", "auto")
        if not args.port:
            port = int(ask("Loopback port", port))
        if not args.context:
            context = int(ask("Context tokens", context))
    if not 0 < port <= 65535 or context < 1:
        raise ValueError("Choose port 1-65535 and a positive context size.")
    if runtime and (backend or args.version):
        raise ValueError("Select an existing --runtime or download with --backend/--version.")
    if backend and backend not in BACKENDS:
        raise ValueError(f"Unknown backend: {backend}")
    if runtime:
        runtime = runtime.expanduser().resolve()
        if not (runtime / "llama-server.exe").is_file():
            raise FileNotFoundError(f"Missing llama-server.exe under {runtime}")
    model = import_model(root, source, args, options, copy=False)
    if not runtime:
        runtime = downloads.install_runtime(root, backend or "auto", args.version)
    return dict(
        engine="llama.cpp",
        runtime=relative(runtime, root),
        model=relative(model, root),
        port=port,
        context=context,
    )


def save_service(path, name, settings, options, initial):
    # Preserve existing comments and ordering. Validate the candidate next to the target
    # so relative model and runtime paths resolve exactly as they will after installation.
    old = "" if initial else path.read_text(encoding="utf-8")
    new = {}
    defaults = {key: options[key] for key in ("mirror", "interface", "doh_url") if key in options}
    if initial and defaults:
        new["downloads"] = defaults
    new["services"] = {name: settings}
    text = (old + "\n" if old else "") + tomli_w.dumps(new)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, suffix=".toml", delete=False
    ) as stage:
        stage.write(text)
    temp = Path(stage.name)
    try:
        Catalog(temp).default(name).check_files()
        if initial:
            temp.rename(path)
        else:
            temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def configure(args):
    initial = args.action == "init"
    interactive = not args.model and not args.basalt_config
    if interactive:
        print("Set up a local service. Press Enter for defaults or q to cancel.")
    if initial:
        if args.directory and args.config:
            raise ValueError("Choose a deployment directory or -c FILE.")
        if args.config:
            path = args.config.resolve()
        else:
            home = Path.home() / "llm"
            directory = args.directory or (
                Path(ask("Deployment directory", home)) if interactive else home
            )
            path = directory.expanduser().resolve() / "llm.toml"
        if path.exists():
            raise FileExistsError(f"{path} already exists. Use service add to extend it.")
    else:
        path = selected_path(args.config)
        if not path.is_file():
            raise FileNotFoundError(f"No deployment at {path}. Run llmctl init first.")
    name = args.name or (ask("Service ID", "chat") if interactive else "chat")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("Use letters, digits, dashes and underscores in a service ID.")
    if not initial and name in Catalog(path).services:
        raise ValueError(f"Service '{name}' already exists in {path}.")
    print(f"Deployment: {path}")
    options = download_options(args, path)
    if interactive:
        engine = ask("Engine (llama.cpp / basalt)", "llama.cpp")
        if engine == "basalt":
            args.runtime = args.runtime or Path(ask("Installed Basalt folder"))
            args.basalt_config = Path(ask("Basalt JSON path"))
        elif engine != "llama.cpp":
            raise ValueError(f"Unknown engine: {engine}")
    if args.basalt_config:
        if not args.runtime or args.backend or args.version or args.port or args.context:
            raise ValueError("Basalt needs --runtime and native JSON settings.")
        settings = dict(
            engine="basalt",
            runtime=relative(args.runtime.resolve(), path.parent),
            config=relative(args.basalt_config.resolve(), path.parent),
        )
    else:
        settings = llama_settings(path.parent, args, options, interactive)
    save_service(path, name, settings, options, initial)
    if initial and not args.config:
        remember(path)
    print(f"Saved {name} in {path}")
    prefix = f'llmctl -c "{path}"' if args.config else "llmctl"
    print(f"Next: {prefix} start {name}")


def doctor(path, explicit):
    print(f"System: {platform.system()} {platform.machine()}, Python {platform.python_version()}")
    print(f"Memory: {psutil.virtual_memory().available / 2**30:.1f} GiB available")
    info = downloads.nvidia()
    if info:
        print("NVIDIA GPU, driver, free VRAM:", flush=True)
        subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.free", "--format=csv,noheader"],
            check=True,
            timeout=15,
        )
    else:
        print("NVIDIA driver not detected. Auto selects CPU.")
    for tool in ("curl.exe", "ssh.exe", "pwsh.exe"):
        print(f"{tool}: {shutil.which(tool) or 'not found'}")
    print(f"Config: {path}")
    if not path.is_file():
        if explicit or saved_path().is_file():
            raise FileNotFoundError(f"Missing deployment: {path}. Use llmctl config PATH.")
        print("No deployment yet. Run llmctl init.")
        return
    print(f"Disk: {shutil.disk_usage(path.parent).free / 2**30:.1f} GiB available")
    catalog = Catalog(path)
    failed = False
    for profiles in catalog.plans.values():
        for plan in profiles.values():
            try:
                plan.check_files()
                state = processes.status(plan, processes.running(plan))["state"]
                failed |= state in ("PortBusy", "NotReady")
                result = f"Files OK, {state} ({plan.url})"
            except FileNotFoundError as exc:
                result = str(exc)
                failed = True
            print(f"  {plan.service}/{plan.profile}: {result}")
    if failed:
        raise SystemExit(1)
