"""Change detection between consecutive leadership snapshots."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any


def compute_leadership_diff(
    current: list[dict[str, Any]],
    previous: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    if previous is None:
        return {
            "checked_at": now_iso,
            "is_initial_snapshot": True,
            "has_changes": False,
            "added": [],
            "removed": [],
            "title_changed": [],
            "total_current": len(current),
            "total_previous": 0,
        }

    prev_map = {e["normalized_name"]: e for e in previous}
    curr_map = {e["normalized_name"]: e for e in current}

    added = [
        {"name": curr_map[k]["name"], "title": curr_map[k]["title"]}
        for k in sorted(set(curr_map) - set(prev_map))
    ]
    removed = [
        {"name": prev_map[k]["name"], "title": prev_map[k]["title"]}
        for k in sorted(set(prev_map) - set(curr_map))
    ]
    title_changed = []
    for k in sorted(set(curr_map) & set(prev_map)):
        old_t = prev_map[k].get("title", "")
        new_t = curr_map[k].get("title", "")
        if old_t != new_t:
            title_changed.append({
                "name": curr_map[k]["name"],
                "old_title": old_t,
                "new_title": new_t,
            })

    has_changes = bool(added or removed or title_changed)
    return {
        "checked_at": now_iso,
        "is_initial_snapshot": False,
        "has_changes": has_changes,
        "added": added,
        "removed": removed,
        "title_changed": title_changed,
        "total_current": len(current),
        "total_previous": len(previous),
    }


def run_diff(
    current: list[dict[str, Any]],
    snapshot_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    previous: list[dict[str, Any]] | None = None
    if snapshot_path.exists():
        try:
            previous = json.loads(snapshot_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = None

    diff = compute_leadership_diff(current, previous)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(diff, indent=2), encoding="utf-8")

    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return diff
