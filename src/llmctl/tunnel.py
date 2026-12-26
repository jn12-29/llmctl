"""Reverse a managed loopback API to the same loopback port on an SSH host."""

import subprocess
import sys
import time

from .catalog import Catalog
from .processes import find, port_of, running, terminate
from .service_log import launch

SSH = [
    "ssh.exe",
    "-o",
    "BatchMode=yes",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "ConnectTimeout=8",
]


def command(plan):
    return [sys.executable, "-B", "-m", "llmctl.tunnel", str(plan.source), plan.service]


def worker(plan):
    cmd = command(plan)
    return find(cmd, lambda args: args[1:] == cmd[1:])


def run(plan):
    port = plan.port
    args = SSH + [
        "-nNT",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=30",
        "-o",
        "ServerAliveCountMax=3",
        "-R",
        f"127.0.0.1:{port}:127.0.0.1:{port}",
        plan.ssh_host,
    ]
    print(f"Monitoring {plan.service} on port {port}.", flush=True)
    while True:
        server = running(plan)
        if server and port_of(plan, server) == port:
            print(f"Connecting to {plan.ssh_host}.", flush=True)
            with subprocess.Popen(args, creationflags=subprocess.CREATE_NO_WINDOW) as ssh:
                try:
                    while ssh.poll() is None and server.is_running():
                        time.sleep(2)
                finally:
                    if ssh.poll() is None:
                        ssh.terminate()
            print(f"SSH exited ({ssh.returncode}).", flush=True)
        time.sleep(5)


def status(plan):
    if not worker(plan):
        return "Stopped"
    server = running(plan)
    if not server or port_of(plan, server) != plan.port:
        return "Waiting"
    probe = (
        f"curl --noproxy '*' -sS --max-time 5 -o /dev/null -w '%{{http_code}}' {plan.url}/v1/models"
    )
    try:
        result = subprocess.run(
            SSH + ["-T", plan.ssh_host, probe], capture_output=True, text=True, timeout=15
        )
    except (subprocess.TimeoutExpired, OSError):
        return "Unreachable"
    expected = "401" if plan.auth else "200"
    return (
        "Reachable"
        if result.returncode == 0 and result.stdout.strip() == expected
        else "Unreachable"
    )


def start(plan, foreground=False):
    proc = worker(plan)
    if not proc:
        if foreground:
            subprocess.run(command(plan), check=True)
            return
        pid, path = launch(command(plan), plan.source.parent, plan.logs / "ssh")
        print(f"SSH worker PID {pid}. Log: {path}", flush=True)
    else:
        print(f"Reusing SSH worker (PID {proc.pid}).")
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        time.sleep(1)
        result = status(plan)
        if result in ("Reachable", "Waiting"):
            print(f"{plan.ssh_host}: {result} ({plan.url}/v1)")
            return
        if result == "Stopped":
            break
    raise RuntimeError(f"SSH not reachable. See logs {plan.service} --ssh.")


def stop(plan):
    proc = worker(plan)
    if proc:
        terminate(proc)
        print(f"SSH to {plan.ssh_host} stopped.")


if __name__ == "__main__":
    run(Catalog(sys.argv[1]).default(sys.argv[2]))
