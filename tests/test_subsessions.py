"""Sub-session metadata, registry, status, and command construction."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from freehand import session, subsessions


def make_parent(tmp_path, monkeypatch, depth=0):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "home"))
    cwd = tmp_path / "work"
    cwd.mkdir()
    return session.create(cwd, interactive=False, project=False,
                          session_id="20260101-000000-abcdef", depth=depth)


def test_new_id_format():
    assert subsessions.ID_RE.fullmatch(subsessions.new_id())


def test_session_records_parent_and_depth(tmp_path, monkeypatch):
    parent = make_parent(tmp_path, monkeypatch)
    child = session.create(tmp_path / "work", interactive=False, project=False,
                           session_id="20260101-000000-123456", parent=parent.name, depth=3)
    info = session.info(child)
    assert info["parent"] == parent.name
    assert info["depth"] == 3


def test_registry_roundtrip_and_status(tmp_path, monkeypatch):
    parent = make_parent(tmp_path, monkeypatch)
    entry = {"id": subsessions.new_id(), "parent": parent.name, "backend": "freehand",
             "task": "do it", "cwd": str(tmp_path / "work"), "pid": os.getpid(),
             "pgid": os.getpgrp(), "started": 0.0, "status": "running",
             "log": str(subsessions.registry(parent) / "x.log"), "session": None}
    subsessions.write_entry(parent, entry)
    assert subsessions.read_entries(parent)[0]["id"] == entry["id"]
    assert subsessions.status(parent, entry) == "running"


def test_status_reads_exit_code(tmp_path, monkeypatch):
    parent = make_parent(tmp_path, monkeypatch)
    entry = {"id": subsessions.new_id(), "pid": 999999, "pgid": 999999,
             "started": 0.0, "status": "running", "session": None}
    subsessions.registry(parent).mkdir(parents=True)
    (subsessions.registry(parent) / f"{entry['id']}.exit").write_text("0\n")
    assert subsessions.status(parent, entry) == "done"
    (subsessions.registry(parent) / f"{entry['id']}.exit").write_text("1\n")
    assert subsessions.status(parent, entry) == "failed"


def _capture_popen(monkeypatch):
    captured = {}

    class Proc:
        pid = os.getpid()

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return Proc()

    monkeypatch.setattr(subsessions.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(subsessions.os, "getpgid", lambda pid: pid)
    return captured


def test_spawn_builds_a_freehand_child(tmp_path, monkeypatch):
    parent = make_parent(tmp_path, monkeypatch)
    captured = _capture_popen(monkeypatch)
    monkeypatch.setenv("FREEHAND_SESSION", str(parent))
    entry = subsessions.spawn(parent, "do it", backend="freehand", model="claude-sonnet-5-5", effort="low")
    assert entry["backend"] == "freehand"
    assert entry["id"] in captured["cmd"]
    assert "--session-id" in captured["cmd"] and parent.name in captured["cmd"]
    assert "--depth" in captured["cmd"] and "1" in captured["cmd"]
    assert "--model" in captured["cmd"] and "claude-sonnet-5-5" in captured["cmd"]
    assert "FREEHAND_SESSION" not in captured["kwargs"]["env"]


def test_spawn_builds_a_cursor_child(tmp_path, monkeypatch):
    parent = make_parent(tmp_path, monkeypatch)
    captured = _capture_popen(monkeypatch)
    monkeypatch.setattr(subsessions, "cursor_agent", lambda: "/fake/cursor-agent")
    entry = subsessions.spawn(parent, "do it", backend="cursor")
    assert entry["backend"] == "cursor" and entry["session"] is None
    cmd = captured["cmd"]
    assert "/fake/cursor-agent" in cmd and "--workspace" in cmd and "--force" in cmd
    assert "--output-format" in cmd and "json" in cmd


def test_depth_limit(tmp_path, monkeypatch):
    parent = make_parent(tmp_path, monkeypatch, depth=2)
    with pytest.raises(subsessions.SubError):
        subsessions.spawn(parent, "nested")
