"""Sub-sessions: child tasks a session runs in the background.

Each child is tracked in the parent's `.state/sub-sessions/<id>.json`. A child is either another
Freehand session (`backend="freehand"`) or a local Cursor Agent run (`backend="cursor"`). The parent
can list, wait for, read, and stop children without touching its own transcript.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from freehand import session as _session

MAX_DEPTH = 2
MAX_CHILDREN = 8
ID_RE = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}")
RUNNER = """#!/bin/sh
exit_file=$1; shift
"$@"
rc=$?
echo "$rc" > "$exit_file"
exit "$rc"
"""


class SubError(Exception):
    pass


def new_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]


def parent_dir(explicit: str | None = None) -> Path:
    if explicit:
        d = _session.find(explicit)
        if d is None:
            raise SubError(f"no single session matches {explicit!r}")
        return d
    env = os.environ.get("FREEHAND_SESSION")
    if env:
        d = Path(env)
        if (d / "session.json").exists():
            return d
    found = _session.for_cwd(Path.cwd(), interactive_only=False)
    if found:
        return found[0]["path"]
    raise SubError("no parent session: run this inside a Freehand session, or pass --parent SESSION")


def registry(parent: Path) -> Path:
    return parent / ".state" / "sub-sessions"


def _entry_path(parent: Path, child: str) -> Path:
    return registry(parent) / f"{child}.json"


def write_entry(parent: Path, entry: dict[str, Any]) -> None:
    d = registry(parent)
    d.mkdir(parents=True, exist_ok=True)
    path = _entry_path(parent, entry["id"])
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_entries(parent: Path) -> list[dict[str, Any]]:
    d = registry(parent)
    if not d.is_dir():
        return []
    entries = []
    for path in d.glob("*.json"):
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict) and entry.get("id"):
            entries.append(entry)
    return sorted(entries, key=lambda e: float(e.get("started") or 0))


def pid_alive(pid: Any) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _exit_code(parent: Path, entry: dict[str, Any]) -> int | None:
    try:
        return int((registry(parent) / f"{entry['id']}.exit").read_text().strip())
    except (OSError, ValueError):
        return None


def status(parent: Path, entry: dict[str, Any]) -> str:
    if entry.get("status") in ("done", "failed", "stopped"):
        return str(entry["status"])
    if pid_alive(entry.get("pid")):
        return "running"
    code = _exit_code(parent, entry)
    if code is None:
        meta: dict[str, Any] = {}
        if entry.get("session"):
            meta = _session.info(Path(str(entry["session"]))).get("meta") or {}
        if meta.get("status") == "failed":
            return "failed"
        return "done"
    return "done" if code == 0 else "failed"


def refresh(parent: Path, entry: dict[str, Any]) -> dict[str, Any]:
    state = status(parent, entry)
    if entry.get("status") != state:
        entry = {**entry, "status": state}
        write_entry(parent, entry)
    return entry


def elapsed(entry: dict[str, Any]) -> str:
    seconds = max(0, int(time.time() - float(entry.get("started") or time.time())))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m{seconds % 60:02d}s"
    return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"


def _runner(parent: Path) -> Path:
    d = registry(parent)
    d.mkdir(parents=True, exist_ok=True)
    path = d / "_runner.sh"
    if not path.exists():
        path.write_text(RUNNER, encoding="utf-8")
        os.chmod(path, 0o700)
    return path


def cursor_agent() -> str:
    found = shutil.which("cursor-agent")
    if found:
        return found
    fallback = Path.home() / ".local" / "bin" / "cursor-agent"
    if fallback.exists():
        return str(fallback)
    raise SubError("cursor-agent not found; install the Cursor CLI or set CURSOR_AGENT")


def spawn(parent: Path, task: str, *, cwd: str | None = None, backend: str = "freehand",
          model: str | None = None, effort: str | None = None) -> dict[str, Any]:
    task = task.strip()
    if not task:
        raise SubError("empty task")
    info = _session.info(parent)
    if not info:
        raise SubError(f"{parent} is not a Freehand session")
    depth = int(info.get("depth") or 0)
    if depth + 1 > MAX_DEPTH:
        raise SubError(f"sub-session depth limit is {MAX_DEPTH}; this session is already at depth {depth}")
    entries = read_entries(parent)
    running = sum(1 for e in entries if status(parent, e) == "running")
    if running >= MAX_CHILDREN:
        raise SubError(f"too many running sub-sessions ({running}); wait for or stop one")

    workdir = Path(cwd or info.get("cwd") or Path.cwd()).expanduser().resolve()
    if not workdir.is_dir():
        raise SubError(f"working directory does not exist: {workdir}")
    child = new_id()
    reg = registry(parent)
    reg.mkdir(parents=True, exist_ok=True)
    log = reg / f"{child}.log"
    exit_file = reg / f"{child}.exit"

    if backend == "freehand":
        cmd = [sys.executable, "-m", "freehand", "-p", task, "--session-id", child,
               "--parent", parent.name, "--depth", str(depth + 1)]
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["--effort", effort]
    elif backend == "cursor":
        cmd = [cursor_agent(), "-p", task, "--output-format", "json",
               "--workspace", str(workdir), "--force"]
        if model:
            cmd += ["--model", model]
    else:
        raise SubError(f"unknown backend {backend!r}; choose freehand or cursor")

    env = dict(os.environ)
    env.pop("FREEHAND_SESSION", None)
    env.pop("FREEHAND_PARENT_SESSION", None)
    with log.open("wb") as out:
        proc = subprocess.Popen(["/bin/sh", str(_runner(parent)), str(exit_file), *cmd],
                                cwd=str(workdir), stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True, env=env)
    entry = {"id": child, "parent": parent.name, "backend": backend, "task": task,
             "cwd": str(workdir), "pid": proc.pid, "pgid": os.getpgid(proc.pid),
             "started": time.time(), "status": "running", "log": str(log),
             "session": str(_session.sessions_dir() / child) if backend == "freehand" else None,
             "depth": depth + 1}
    write_entry(parent, entry)
    return entry


def find_entry(parent: Path, prefix: str) -> dict[str, Any]:
    entries = [e for e in read_entries(parent) if str(e.get("id", "")).startswith(prefix)]
    if not entries:
        raise SubError(f"no sub-session matches {prefix!r}")
    if len(entries) > 1:
        raise SubError(f"{prefix!r} matches {len(entries)} sub-sessions; use a longer id")
    return entries[0]


def stop(parent: Path, entry: dict[str, Any]) -> dict[str, Any]:
    if status(parent, entry) != "running":
        return refresh(parent, entry)
    try:
        os.killpg(int(entry["pgid"]), signal.SIGTERM)
    except (OSError, KeyError, TypeError):
        pass
    for _ in range(30):
        if not pid_alive(entry.get("pid")):
            break
        time.sleep(0.1)
    if pid_alive(entry.get("pid")):
        try:
            os.killpg(int(entry["pgid"]), signal.SIGKILL)
        except (OSError, KeyError, TypeError):
            pass
    entry = {**entry, "status": "stopped"}
    write_entry(parent, entry)
    return entry


def tail(entry: dict[str, Any], lines: int = 40) -> str:
    try:
        text = Path(str(entry["log"])).read_text(encoding="utf-8", errors="replace")
    except (OSError, KeyError):
        return ""
    return "\n".join(text.splitlines()[-max(1, lines):])


def _last_assistant(session_dir: Path) -> str:
    try:
        items = json.loads((session_dir / "transcript.json").read_text(encoding="utf-8")).get("items") or []
    except (OSError, ValueError, AttributeError):
        return ""
    for item in reversed(items):
        if item.get("role") != "assistant":
            continue
        content = item.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            text = "".join(str(b.get("text") or "") for b in content
                           if isinstance(b, dict) and b.get("type") in ("text", "output_text"))
            if text.strip():
                return text
    return ""


def result(entry: dict[str, Any]) -> str:
    """The child's final answer: its transcript for Freehand, its JSON result for Cursor."""
    if entry.get("backend") == "freehand" and entry.get("session"):
        text = _last_assistant(Path(str(entry["session"])))
        if text.strip():
            return text
    text = tail(entry, 200)
    if entry.get("backend") == "cursor":
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                for key in ("result", "text", "message", "content"):
                    value = data.get(key)
                    if isinstance(value, str) and value.strip():
                        return value
        except ValueError:
            for line in reversed(text.splitlines()):
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if isinstance(data, dict) and isinstance(data.get("result"), str):
                    return data["result"]
    return text
