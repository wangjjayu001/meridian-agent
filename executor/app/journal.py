"""Per-principal checkpoints and typed notes. Model proposals do not become shared rules."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing

from . import config


class Journal:
    def __init__(self, payload):
        scope = [payload.get("space_id"), payload.get("user_id"), payload.get("agent", {}).get("id")]
        if not all(scope) or not payload.get("session_id"):
            raise ValueError("缺少记忆身份或会话")
        name = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
        folder = config.DATA_DIR / "journals" / name[:2]
        folder.mkdir(parents=True, exist_ok=True)
        self.db = folder / (name + ".db")
        self.session = payload["session_id"]
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL, session TEXT NOT NULL,
                state TEXT NOT NULL, created INTEGER NOT NULL DEFAULT (unixepoch()));
            CREATE TABLE IF NOT EXISTS checkpoints (
                session TEXT PRIMARY KEY, state TEXT NOT NULL, updated INTEGER NOT NULL DEFAULT (unixepoch()));
            """)

    def note(self, text, explicit=False):
        text = text.strip()
        if (
            not text
            or len(text) > 600
            or re.search(r"口令|密码|api[_ -]?key|bearer\s|密钥|身份证", text, re.I)
        ):
            raise ValueError("内容为空、过长或包含敏感信息")
        kind = "preference" if explicit else "experience"
        key = hashlib.sha256((kind + text).encode()).hexdigest()
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute(
                "INSERT OR IGNORE INTO notes(id,kind,body,session,state) VALUES(?,?,?,?,?)",
                (key, kind, text, self.session, "active" if explicit else "pending"),
            )
        return key[:12]

    def restore(self, message):
        pref = re.fullmatch(r"(?:请)?记住偏好[：:]\s*(.{1,200})", message.strip())
        if pref:
            self.note(pref[1], explicit=True)
        with closing(sqlite3.connect(self.db)) as con, con:
            if message.strip() == "清除我的偏好":
                con.execute("DELETE FROM notes WHERE kind='preference'")
            rows = con.execute("""SELECT body FROM notes WHERE kind='preference' AND state='active'
                                  ORDER BY rowid DESC LIMIT 6""").fetchall()
            row = con.execute("SELECT state FROM checkpoints WHERE session=?", (self.session,)).fetchone()
        return {"preferences": [r[0] for r in rows], "checkpoint": json.loads(row[0]) if row else {}}

    def checkpoint(self, state):
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute(
                "INSERT OR REPLACE INTO checkpoints(session,state) VALUES(?,?)",
                (self.session, json.dumps(state, ensure_ascii=False)),
            )


def compare_policies(cases, baseline, candidate):
    """Pure replay against independently labelled cases. No tool or write capabilities."""
    diffs = []
    for case in cases:
        before, after = baseline(case["input"]), candidate(case["input"])
        actual = case.get("expected")
        change = "unchanged"
        if before != after:
            if actual is None:
                change = "needs_review"
            elif before == actual:
                change = "regressed"
            elif after == actual:
                change = "fixed"
            else:
                change = "still_wrong"
        diffs.append({"id": case["id"], "before": before, "after": after, "change": change})
    return {
        "cases": diffs,
        "automatic_publish": False,
        "blocked": not diffs
        or any(d["change"] in {"regressed", "still_wrong", "needs_review"} for d in diffs),
    }
