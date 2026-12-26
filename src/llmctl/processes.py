"""Identify managed servers by executable and model/config, never by port alone."""

import http.client
import json
import socket
import time
from pathlib import Path

import psutil

from . import service_log


def find(command, matches):
    exe = Path(command[0])
    for proc in psutil.process_iter(["name"]):
        if (proc.info["name"] or "").lower() != exe.name.lower():
            continue
        try:
            if Path(proc.exe()) == exe and matches(proc.cmdline()):
                return proc
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue


def running(plan):
    if plan.engine == "basalt":
        return find(plan.command, lambda args: args[1:] == plan.command[1:])
    # Launch overrides can change port and context without changing service identity.
    identity = plan.command[1 : plan.command.index("--port")]
    return find(
        plan.command,
        lambda args: (
            args[1 : 1 + len(identity)] == identity and "--port" in args and "--ctx-size" in args
        ),
    )


def option(args, name):
    return args[args.index(name) + 1]


def port_of(plan, proc):
    if proc and plan.engine == "llama.cpp":
        return int(option(proc.cmdline(), "--port"))
    return plan.port


def api(port, path, body=None, timeout=2):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        if body is None:
            conn.request("GET", path)
        else:
            conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status == 200:
            return json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        conn.close()


def ready(plan, port):
    data = api(port, "/health") or {}
    if plan.engine == "basalt":
        return data.get("loaded") and data.get("model") == plan.alias
    return data.get("status") == "ok"


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def status(plan, proc):
    port = port_of(plan, proc)
    if proc:
        state = "Ready" if ready(plan, port) else "NotReady"
    else:
        state = "PortBusy" if listening(port) else "Stopped"
    return dict(
        service=plan.service,
        state=state,
        pid=proc.pid if proc else None,
        api=f"http://127.0.0.1:{port}/v1",
        model=plan.alias,
    )


def terminate(proc):
    children = proc.children(recursive=True)
    proc.kill()
    # Basalt and venv launchers close their own child jobs on exit.
    _, remaining = psutil.wait_procs(children, timeout=1)
    for child in remaining:
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs([proc, *remaining], timeout=10)
    if alive:
        raise RuntimeError(f"Still running: {[p.pid for p in alive]}")


def stop(plan, proc):
    if not proc:
        print(f"{plan.service} already stopped.")
        return
    if plan.engine == "basalt" and ready(plan, plan.port):
        api(plan.port, "/v1/unload", {"model": plan.alias}, timeout=15)
    if proc.is_running():
        terminate(proc)
    print(f"{plan.service} stopped.")


def start(plan, proc):
    if proc:
        print(f"Reusing {plan.service} (PID {proc.pid}).")
    else:
        pid, path = service_log.launch(plan.command, plan.runtime, plan.logs)
        print(f"Loading {plan.service} (PID {pid}). Log: {path}", flush=True)
        proc = psutil.Process(pid)
    deadline = time.monotonic() + 300
    while proc.is_running():
        if ready(plan, plan.port):
            print(f"Ready: {plan.url}/v1 ({plan.alias})", flush=True)
            return proc
        if time.monotonic() >= deadline:
            raise RuntimeError(f"PID {proc.pid} still not ready. Check logs {plan.service}.")
        time.sleep(1)
    raise RuntimeError(f"{plan.service} exited before readiness. Check logs {plan.service}.")
