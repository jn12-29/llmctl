"""Keep a dedicated reader for each detached process until its output closes."""

import os
import subprocess
import sys
import time
from collections import deque
from datetime import datetime
from pathlib import Path


def stamp():
    for line in sys.stdin.buffer:
        now = datetime.now().isoformat(sep=" ", timespec="milliseconds")
        sys.stdout.buffer.write(f"[{now}] ".encode() + line)


def launch(command, cwd, directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".log")
    window = subprocess.STARTUPINFO()
    window.dwFlags = subprocess.STARTF_USESHOWWINDOW
    window.wShowWindow = subprocess.SW_HIDE
    flags = subprocess.CREATE_BREAKAWAY_FROM_JOB
    with path.open("xb") as log:
        proc = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            startupinfo=window,
            creationflags=flags | subprocess.CREATE_NEW_CONSOLE,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        with proc.stdout:
            subprocess.Popen(
                [sys._base_executable, "-u", __file__],
                stdin=proc.stdout,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=flags | subprocess.CREATE_NO_WINDOW,
            )
    return proc.pid, path


def show(directory: Path, tail, follow):
    path = max(directory.glob("*.log"), default=None)
    if path is None:
        print(f"No runs logged in {directory}")
        return
    print(path, file=sys.stderr)
    with path.open(encoding="utf-8", errors="replace") as stream:
        sys.stdout.writelines(deque(stream, maxlen=tail))
        sys.stdout.flush()
        while follow:
            line = stream.readline()
            if line:
                print(line, end="", flush=True)
            else:
                time.sleep(0.3)


if __name__ == "__main__":
    stamp()
