"""Run and inspect local inference services on Windows."""

import argparse
import json
import subprocess
import sys
import zipfile
from importlib.metadata import version
from pathlib import Path

import psutil

from . import downloads, manager, service_log, setup, tunnel
from .catalog import Catalog


def deployment(args):
    if args.action == "config" and args.path:
        if args.config:
            raise ValueError("Use either --config PATH or config PATH.")
        catalog = Catalog(args.path)
        setup.remember(catalog.path)
        return catalog
    path = setup.selected_path(args.config)
    if not path.is_file():
        raise FileNotFoundError(f"No deployment at {path}. Run llmctl init or llmctl config PATH.")
    return Catalog(path)


def positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def parse(argv):
    parser = argparse.ArgumentParser(
        description=__doc__,
        prog="llmctl",
        epilog="No command: interactive menu in a terminal, status otherwise.",
    )
    parser.add_argument("--version", action="version", version=f"llmctl {version('llmctl-win')}")
    parser.add_argument(
        "-c", "--config", type=Path, help="Override the deployment for this invocation"
    )
    commands = parser.add_subparsers(dest="action", metavar="COMMAND")
    setup.register(commands, positive)
    config = commands.add_parser("config", help="Show the active TOML path or set a user default")
    config.add_argument(
        "path", type=Path, nargs="?", help="Remember this deployment from any directory"
    )
    commands.add_parser("menu", help="Select profiles, stop services or inspect logs")
    commands.add_parser("list", help="List all profiles and local tasks")
    status = commands.add_parser("status", help="Check process, API and SSH status")
    status.add_argument("service", nargs="?")
    status.add_argument("--json", action="store_true", help="Print machine-readable status")
    for name, text in [
        ("start", "Start or reuse a service. Omit SERVICE to choose a profile"),
        ("switch", "Stop the active model and start the selected profile"),
    ]:
        cmd = commands.add_parser(name, help=text, description=text)
        cmd.add_argument("service", nargs="?")
        cmd.add_argument("-p", "--profile", help="Profile ID from list (default: default)")
        cmd.add_argument(
            "--context-length", type=positive, dest="context", help="llama.cpp context size"
        )
        cmd.add_argument("--draft-tokens", type=positive, help="llama.cpp maximum draft tokens")
        cmd.add_argument("--port", type=positive, help="llama.cpp loopback port")
    commands.add_parser("stop", help="Stop one service and its tunnel").add_argument("service")
    logs = commands.add_parser("logs", help="Read the latest timestamped run log")
    logs.add_argument("service")
    logs.add_argument("--ssh", action="store_true", help="Show SSH worker output")
    logs.add_argument("-n", "--tail", type=positive, default=40, help="Last N lines (default: 40)")
    logs.add_argument("-f", "--follow", action="store_true", help="Keep reading until Ctrl+C")
    ssh = commands.add_parser("tunnel", help="Manage SSH reverse forwarding")
    ssh.add_argument("service")
    ssh.add_argument(
        "operation", choices=["status", "start", "stop", "run"], default="status", nargs="?"
    )
    lan = commands.add_parser("lan", help="Inspect or change Windows LAN forwarding")
    lan.add_argument("service")
    lan.add_argument(
        "operation", choices=["status", "on", "off", "update"], default="status", nargs="?"
    )
    task = commands.add_parser("run", help="Run a local task from the deployment file")
    task.add_argument("task")
    task.add_argument("args", nargs=argparse.REMAINDER)
    return parser.parse_args(argv)


def show_status(rows):
    print(f"{'SERVICE':12} {'STATE':10} {'PROFILE':10} {'PID':>7}  {'API':27} MODEL")
    for row in rows:
        print(
            f"{row['service']:12} {row['state']:10} {row.get('profile', '-'):10} "
            f"{row['pid'] or '-':>7}  {row['api']:27} {row['model']}"
        )
        if "ssh" in row:
            print(f"  SSH  {row['ssh_host']}  {row['ssh']}")


def profiles(catalog, numbered=True):
    items = [plan for variants in catalog.plans.values() for plan in variants.values()]
    for i, plan in enumerate(items, 1):
        prefix = f"  {i}. " if numbered else ""
        print(f"{prefix}{plan.service:10} {plan.profile:10} {plan.label}")
    return items


def read(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def choose(items, prompt):
    while True:
        choice = read(prompt)
        if choice.lower() in ("q", ""):
            return
        if choice.isdecimal() and 1 <= int(choice) <= len(items):
            return items[int(choice) - 1]
        print("Invalid selection.")


def stop(catalog, name):
    default = catalog.default(name)
    manager.stop(*manager.active(catalog).get(name, (default, None)))


def menu(catalog):
    while True:
        print("\nLocal inference\n")
        rows = manager.status(catalog)
        show_status(rows)
        print("\nLaunch profiles")
        items = profiles(catalog)
        print("\n  [s] Stop    [l] Logs    [r] Refresh    [q] Quit")
        choice = read("Select a profile number or an action: ").lower()
        if choice in ("", "q"):
            return
        if choice == "r":
            continue
        if choice in ("s", "l"):
            names = [r["service"] for r in rows if choice == "l" or r["pid"]]
            if not names:
                print("No running services.")
                continue
            for i, name in enumerate(names, 1):
                print(f"  {i}. {name}")
            name = choose(names, "Select service [q to cancel]: ")
            if name and choice == "s":
                stop(catalog, name)
            elif name:
                service_log.show(catalog.default(name).logs, 15, False)
        elif choice.isdecimal() and 1 <= int(choice) <= len(items):
            plan = items[int(choice) - 1]
            changes = [
                r["service"]
                for r in rows
                if r["pid"] and (r["service"], r["profile"]) != (plan.service, plan.profile)
            ]
            if (
                changes
                and read(
                    f"Switch from {', '.join(changes)} to {plan.service}/{plan.profile}? [y/N] "
                ).lower()
                != "y"
            ):
                continue
            manager.start(catalog, plan, switch=bool(changes))
        else:
            print("Invalid selection.")


def dispatch(catalog, args):
    action = args.action or ("menu" if sys.stdin.isatty() and sys.stdout.isatty() else "status")
    if action == "config":
        print(catalog.path)
    elif action == "menu":
        menu(catalog)
    elif action == "list":
        profiles(catalog, numbered=False)
        for name, task in catalog.tasks.items():
            print(f"run {name:17} {task.get('description', '')}")
    elif action == "status":
        rows = manager.status(catalog, args.service)
        if args.json:
            print(json.dumps(rows))
        else:
            show_status(rows)
    elif action in {"start", "switch"}:
        name, profile = args.service, args.profile or "default"
        if not name:
            if args.profile:
                raise ValueError("Specify a service with --profile.")
            if action == "switch":
                print("Switch replaces the active service and its tunnel.")
            item = choose(profiles(catalog), "Select a profile [number, q to cancel]: ")
            if not item:
                return
            name, profile = item.service, item.profile
        overrides = {k: vars(args)[k] for k in ("context", "draft_tokens", "port") if vars(args)[k]}
        manager.start(catalog, catalog.resolve(name, profile, **overrides), action == "switch")
    elif action == "stop":
        stop(catalog, args.service)
    elif action == "logs":
        directory = catalog.default(args.service).logs
        service_log.show(directory / "ssh" if args.ssh else directory, args.tail, args.follow)
    elif action == "tunnel":
        plan = catalog.default(args.service)
        if not plan.ssh_host:
            raise ValueError(f"No ssh_host configured for {plan.service}.")
        if args.operation == "status":
            print(f"{plan.ssh_host}: {tunnel.status(plan)}")
        elif args.operation == "stop":
            tunnel.stop(plan)
        else:
            tunnel.start(plan, args.operation == "run")
    elif action == "lan":
        plan = catalog.default(args.service)
        lan = catalog.services[plan.service].get("lan")
        if not lan:
            raise ValueError(f"No LAN forwarding configured for {plan.service}.")
        subprocess.run(
            [
                "pwsh",
                "-NoProfile",
                "-File",
                Path(__file__).with_name("lan.ps1"),
                args.operation,
                "-Port",
                str(plan.port),
                "-InterfaceAlias",
                lan["interface"],
                "-RuleName",
                lan["rule"],
            ],
            check=True,
        )
    elif action == "run":
        manager.run_task(catalog, args.task, args.args)


def main():
    # Keep redirected logs and CLI output in UTF-8 on Windows.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        args = parse(sys.argv[1:])
        path = setup.selected_path(args.config)
        if args.action in ("init", "service"):
            setup.configure(args)
        elif args.action == "doctor":
            setup.doctor(path, args.config)
        elif args.action == "runtime":
            print(downloads.install_runtime(path.parent, args.backend or "auto", args.version))
        elif args.action == "model":
            setup.import_model(
                path.parent, args.source, args, setup.download_options(args, path), copy=True
            )
        else:
            dispatch(deployment(args), args)
    except EOFError:
        sys.exit("Input ended. Use --model or --basalt-config for unattended setup.")
    except KeyboardInterrupt:
        sys.exit(130)
    except KeyError as exc:
        sys.exit(f"Invalid configuration. Check field or engine: {exc}")
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    except (
        ValueError,
        OSError,
        RuntimeError,
        psutil.Error,
        zipfile.BadZipFile,
        subprocess.TimeoutExpired,
    ) as exc:
        sys.exit(f"Error: {exc}")
