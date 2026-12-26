"""One lifecycle for interactive, command-line and task launches."""

import subprocess
import sys

from . import processes, tunnel


def active(catalog):
    found = {}
    for key, profiles in catalog.plans.items():
        for plan in profiles.values():
            proc = processes.running(plan)
            if proc:
                found[key] = plan, proc
                break
    return found


def status(catalog, service=None):
    if service:
        catalog.default(service)
    found = active(catalog)
    rows = []
    for key, variants in catalog.plans.items():
        if service and key != service:
            continue
        default = variants["default"]
        plan, proc = found.get(key, (default, None))
        row = processes.status(plan, proc)
        if default.ssh_host:
            row["ssh_host"] = default.ssh_host
            row["ssh"] = tunnel.status(default)
        if proc:
            args = proc.cmdline()
            matches = [p for p in variants.values() if p.command[1:] == args[1:]]
            forwarding = row.get("ssh", "Stopped") != "Stopped"
            row["profile"] = next((p.profile for p in matches if p.tunnel == forwarding), "custom")
            row["context"] = (
                int(processes.option(args, "--ctx-size"))
                if plan.engine == "llama.cpp"
                else plan.context
            )
        rows.append(row)
    return rows


def stop(plan, proc):
    if plan.ssh_host:
        tunnel.stop(plan)
    processes.stop(plan, proc)


def start(catalog, plan, switch=False):
    plan.check_files()
    found = active(catalog)
    proc = None
    for key, (_, instance) in found.items():
        if key == plan.service and instance.cmdline()[1:] == plan.command[1:]:
            proc = instance
        elif not switch:
            raise RuntimeError(
                f"{key} is running. Use switch {plan.service} --profile {plan.profile} to replace it."
            )
    if (
        not proc
        and processes.listening(plan.port)
        and all(processes.port_of(p, inst) != plan.port for p, inst in found.values())
    ):
        raise RuntimeError(f"{plan.url} is already in use.")
    for current, instance in found.values():
        if instance != proc:
            stop(current, instance)
    if switch and plan.ssh_host and not plan.tunnel:
        tunnel.stop(plan)
    server = processes.start(plan, proc)
    if plan.tunnel:
        tunnel.start(catalog.default(plan.service))
    return server


def run_task(catalog, name, args):
    if name not in catalog.tasks:
        raise ValueError(f"Unknown task '{name}'. See list.")
    task = catalog.tasks[name]
    values = {"python": sys.executable, "root": str(catalog.path.parent)}
    if "service" in task:
        plan = catalog.resolve(task["service"], task.get("profile", "default"))
        values.update(runtime=plan.runtime, alias=plan.alias, port=plan.port)
        if plan.engine == "basalt":
            values["config"] = plan.files[0]
        if task.get("start"):
            values["pid"] = start(catalog, plan).pid
    command = [arg.format_map(values) for arg in task["command"]]
    subprocess.run([*command, *args], cwd=catalog.path.parent, check=True)
