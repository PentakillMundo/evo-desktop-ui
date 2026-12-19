"""Read desktop task lifecycle metadata from local Codex session records."""

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path


FRESH_SECONDS = 180
TAIL_BYTES = 512 * 1024
LIFECYCLE = re.compile(rb'"(?:task_started|task_complete|turn_aborted|turn_context)"')


def active_tasks(lines):
    """Return all active modes, including overlapping turns in one session."""
    turns = {}
    for line in lines:
        if not LIFECYCLE.search(line):
            continue
        try:
            record = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(record, dict):
            continue
        payload = record.get("payload")
        if not isinstance(payload, dict):
            continue
        kind = record.get("type")
        event = payload.get("type")
        turn_id = payload.get("turn_id")
        if kind == "event_msg" and event == "turn_aborted" and turn_id is None:
            turns.clear()
        if not isinstance(turn_id, str) or not turn_id:
            continue
        if kind == "event_msg" and event == "task_started":
            if payload.get("root_turn_id") in (None, turn_id):
                turns[turn_id] = ("text",)
        elif kind == "turn_context" and turn_id in turns:
            realtime = payload.get("realtime_active")
            if type(realtime) is bool:
                # Realtime indicates an open voice session, even on typed turns.
                turns[turn_id] = ("text", "voice") if realtime else ("text",)
        elif kind == "event_msg" and event in ("task_complete", "turn_aborted"):
            turns.pop(turn_id, None)
    return {mode for modes in turns.values() for mode in modes}



def read_desktop_task(path, size):
    with path.open("rb") as stream:
        header = json.loads(stream.readline(TAIL_BYTES))
        if not isinstance(header, dict) or header.get("type") != "session_meta":
            return None
        metadata = header.get("payload")
        if not isinstance(metadata, dict) or metadata.get("originator") != "codex_work_desktop":
            return None
        if isinstance(metadata.get("source"), dict) and "subagent" in metadata["source"]:
            return None
        start = max(stream.tell(), size - TAIL_BYTES)
        stream.seek(start - 1)
        if stream.read(1) != b"\n":
            stream.readline(TAIL_BYTES)
        data = stream.read(TAIL_BYTES)
        lines = data.splitlines()
        if lines and not data.endswith(b"\n"):
            lines.pop()
        modes = active_tasks(lines)
        if not modes:
            return None
        # Windows can keep LastWriteTime unchanged while Codex has the file
        # open for writing. Freshness comes from a complete record, not stat().
        for line in reversed(lines):
            try:
                record = json.loads(line)
                stamp = record.get("timestamp")
                if isinstance(stamp, str):
                    recorded_at = datetime.fromisoformat(stamp)
                    if recorded_at.tzinfo is not None:
                        return modes, recorded_at.timestamp()
            except (AttributeError, UnicodeError, ValueError, OverflowError):
                continue
        return None


class CodexActivity:
    def __init__(self, sessions=None):
        self.sessions = sessions or Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "sessions"
        self.cache = {}

    def poll(self, now):
        # A fresh record can land in yesterday's or tomorrow's directory near a time-zone boundary.
        today = datetime.fromtimestamp(now)
        dates = {(today + timedelta(days=delta)).strftime("%Y/%m/%d") for delta in (-1, 0, 1)}
        entries = []
        for date in dates:
            try:
                for path in (self.sessions / date).glob("rollout-*.jsonl"):
                    stat = path.stat()
                    entries.append((stat.st_mtime_ns, stat.st_size, path))
            except OSError:
                continue
        next_cache = {}
        modes = set()
        for modified, size, path in sorted(entries, reverse=True)[:16]:
            key = (path, modified, size)
            try:
                activity = self.cache[key] if key in self.cache else read_desktop_task(path, size)
            except (OSError, ValueError, UnicodeError):
                continue
            next_cache[key] = activity
            if activity is not None:
                active_modes, recorded_at = activity
                if -5 <= now - recorded_at <= FRESH_SECONDS:
                    modes.update(active_modes)
        self.cache = next_cache
        return modes
