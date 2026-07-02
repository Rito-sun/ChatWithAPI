import argparse
import subprocess
import sys
import time
from pathlib import Path

import uvicorn


if __package__ in {None, ""}:
    project_root = Path(__file__).resolve().parents[1]
    root_str = str(project_root)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

from backend.app.config import settings


def _list_listening_pids(port: int) -> list[int]:
    try:
        result = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
        )
    except Exception:
        return []

    pids = []
    suffix = f":{port}"
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        local_addr = parts[1]
        state = parts[3].upper()
        pid_text = parts[4]
        if not local_addr.endswith(suffix):
            continue
        if state != "LISTENING":
            continue
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        if pid not in pids:
            pids.append(pid)
    return pids


def _kill_pids(pids: list[int]) -> None:
    for pid in pids:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"],
            capture_output=True,
            text=True,
            check=False,
        )


def _parse_args():
    parser = argparse.ArgumentParser(description="Run the backend dev server.")
    parser.add_argument(
        "--no-reload",
        action="store_true",
        help="Disable uvicorn auto reload to avoid reloader child processes.",
    )
    parser.add_argument(
        "--kill-port",
        action="store_true",
        help="Kill existing process(es) occupying the configured port before starting.",
    )
    return parser.parse_args()


def main():
    args = _parse_args()
    port = settings.port
    busy_pids = _list_listening_pids(port)

    if busy_pids and args.kill_port:
        print(f"Port {port} is already occupied by PID(s): {', '.join(map(str, busy_pids))}. Killing them...")
        _kill_pids(busy_pids)
        time.sleep(1)
        busy_pids = _list_listening_pids(port)

    if busy_pids:
        pid_list = ", ".join(map(str, busy_pids))
        taskkill_cmd = " & ".join(f"taskkill /PID {pid} /F" for pid in busy_pids)
        raise SystemExit(
            f"Port {port} is already in use by PID(s): {pid_list}.\n"
            f"Stop the old process first, then restart.\n"
            f"Suggested commands:\n"
            f"  netstat -ano | findstr :{port}\n"
            f"  {taskkill_cmd}\n"
            f"Or start with: python backend/dev_run.py --kill-port"
        )

    uvicorn.run(
        "backend.app.main:app",
        host=settings.host,
        port=port,
        reload=not args.no_reload,
    )


if __name__ == "__main__":
    main()
