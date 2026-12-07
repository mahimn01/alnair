#!/usr/bin/env python3
"""Alnair's status line for Gemini sessions (Antigravity CLI).

agy runs this after each state change and pipes its status JSON on stdin (see agy's statusLine setting). The first
printed line is the bar: model, context use, the plan's Gemini quota, Code Mode, and the Alnair run. A second line
appears only when there is something to act on.

It also records the session's conversation id and transcript path in the run folder (agy-session.json), which is
how the launcher finds the transcript for the session note after agy exits. Read-only otherwise; never fails the
session (a broken payload prints a short notice instead).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

CODE_MODE_WORDS = {"unavailable": "code mode n/a (agy has none)", "off": "code mode off"}


def record(run: Path | None, data: dict) -> None:
    if run is None or not run.is_dir():
        return
    entry = {"conversation_id": data.get("conversation_id") or data.get("session_id"),
             "transcript_path": data.get("transcript_path"), "model": (data.get("model") or {}).get("id")}
    if not entry["conversation_id"] and not entry["transcript_path"]:
        return
    path = run / "agy-session.json"
    try:
        if json.loads(path.read_text()) == entry:
            return
    except (OSError, ValueError):
        pass
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(entry))
    tmp.replace(path)


def quota_left(data: dict, key: str) -> int | None:
    bucket = (data.get("quota") or {}).get(key) or {}
    frac = bucket.get("remaining_fraction")
    return round(100 * frac) if isinstance(frac, (int, float)) else None


def hours(seconds) -> str:
    if not isinstance(seconds, (int, float)):
        return "later"
    h, m = divmod(int(seconds) // 60, 60)
    return f"in {h}h{m:02d}m" if h else f"in {m}m"


def render(data: dict, env: dict) -> list[str]:
    model = (data.get("model") or {})
    parts = ["Alnair · Gemini", str(model.get("display_name") or model.get("id") or env.get("ALNAIR_GEMINI_MODEL_ID") or "model ?")]
    if model.get("effort"):
        parts[-1] += f" ({model['effort']} effort)" if str(model["effort"]).lower() not in parts[-1].lower() else ""
    warnings = []
    ctx = data.get("context_window") or {}
    used = ctx.get("used_percentage")
    if isinstance(used, (int, float)):
        parts.append(f"ctx {round(used)}%")
        if used >= 85:
            warnings.append("Context nearly full: agy compacts soon and loses detail. Save decisions with session_append.")
    for key, label in (("gemini-5h", "5h"), ("gemini-weekly", "week")):
        left = quota_left(data, key)
        if left is None:
            continue
        parts.append(f"{label} {left}% left")
        if left <= 15:
            when = hours(((data.get("quota") or {}).get(key) or {}).get("reset_in_seconds"))
            warnings.append(f"Gemini {label} limit nearly used ({left}% left, resets {when}). Alnair keeps AI credits off.")
    if data.get("cycle_mode"):
        parts.append(str(data["cycle_mode"]))
    shown = CODE_MODE_WORDS.get(env.get("ALNAIR_GEMINI_CODE_MODE") or "")
    if shown:
        parts.append(shown)
    if env.get("CLAUDE_MEM_SESSION_ID"):
        parts.append("run " + env["CLAUDE_MEM_SESSION_ID"][:8])
    lines = [" · ".join(parts)]
    if warnings:
        lines.append("⚠ " + warnings[0])
    return lines


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path)
    opt = p.parse_args(argv)
    try:
        data = json.loads(sys.stdin.read() or "{}")
        if not isinstance(data, dict):
            data = {}
        try:
            record(opt.run, data)
        except OSError:
            pass
        print("\n".join(render(data, dict(os.environ))))
    except Exception as error:  # noqa: BLE001 - a status bar must never break the session
        print(f"Alnair status unavailable ({type(error).__name__})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
