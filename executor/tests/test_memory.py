import asyncio
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app import config, recall
from app.agent import Run
from app.journal import Journal, compare_policies


class RecallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = patch.object(config, "DATA_DIR", Path(tmp.name))
        override.start()
        self.addCleanup(override.stop)
        self.root = Path(tmp.name) / "memory" / "a" / "docs"
        self.root.mkdir(parents=True)
        self.req = dict(space_id="a", store_ids=["docs"], documents=[], query="Q-12")
        self.policy = Path(tmp.name) / "governance/a/docs.json"
        self.policy.parent.mkdir(parents=True)
        events = []
        for i, content in enumerate(["容量不符", "人工复核", "检查价格"], start=1):
            path = f"{i}.md"
            (self.root / path).write_text(content, encoding="utf8")
            self.req["documents"].append(dict(store_id="docs", path="/" + path, doc_id=i))
            events.append(
                dict(
                    case="Q-12",
                    id=str(i),
                    sha256=hashlib.sha256(content.encode()).hexdigest(),
                    valid_from=f"2026-01-0{i}T00:00:00Z",
                    recorded_at=f"2026-02-0{i}T00:00:00Z",
                    requires=[str(i - 1)] if i > 1 else [],
                )
            )
        self.policy.write_text(json.dumps({"events": events}))
        self.payload = dict(
            space_id="a",
            user_id=123,
            session_id="thread",
            agent={"id": "agent"},
            memory_enabled=True,
            workspace_dir=str(Path(tmp.name) / "workspace"),
        )

    def ids(self, **extra):
        with patch.object(recall.knowledge, "dense_search", side_effect=TimeoutError()):
            res = recall.retrieve({**self.req, **extra})
        return [r["evidence"] for r in res["results"]]

    def test_as_of_and_late_arrival(self):
        self.assertEqual(self.ids(), ["1", "2", "3"])
        self.assertEqual(self.ids(as_of="2026-01-02T00:00:00Z"), ["1", "2"])
        self.assertEqual(self.ids(known_at="2026-02-01T03:00:00Z"), ["1"])
        self.assertRaises(ValueError, self.ids, as_of="2026-01-01")

    def test_removal_propagates_without_mutating(self):
        self.assertEqual(self.ids(excluded=["2"]), ["1"])
        self.assertEqual(self.ids(excluded=["1"]), [])
        self.assertEqual(self.ids(), ["1", "2", "3"])

    def test_stale_and_deleted_documents(self):
        self.assertEqual(len(self.ids()), 3)
        (self.root / "2.md").write_text("已更正", encoding="utf8")
        self.assertEqual(self.ids(), ["1"])
        (self.root / "1.md").unlink()
        self.assertEqual(self.ids(), [])

    def test_expiry_and_retraction(self):
        events = [
            {"id": "expired", "valid_to": "2025-01-01T00:00:00Z"},
            {"id": "no", "revoked": True},
            {"id": "late", "recorded_at": "2029-01-01T00:00:00Z"},
            {"id": "current"},
        ]
        t = recall.instant("2026-01-01T00:00:00Z", 0)
        self.assertEqual(list(recall.visible_events(events, t, t, [])), ["current"])

    def test_space_scope(self):
        self.assertEqual(self.ids(space_id="b"), [])
        self.assertEqual(self.ids(store_ids=[]), [])
        self.assertEqual(self.ids(store_ids=["other"]), [])
        self.assertRaises(ValueError, asyncio.run, recall.authorized(self.payload, ["docs"]))

    def test_lexical_degradation(self):
        self.assertIn("1", self.ids(query="容量不符"))
        self.assertEqual(self.ids(query="明天天气"), [])

    def test_journal(self):
        first = Journal(self.payload)
        first.note("never make candidates into policy")
        first.restore("记住偏好：简洁中文")
        first.checkpoint({"constraints": ["只读"]})
        self.assertEqual(Journal(self.payload).restore("")["checkpoint"]["constraints"], ["只读"])
        other = Journal(dict(self.payload, session_id="other")).restore("")
        self.assertEqual(other, {"preferences": ["简洁中文"], "checkpoint": {}})
        for field in ("user_id", "space_id", "agent"):
            value = {"id": "other"} if field == "agent" else "other"
            self.assertEqual(Journal(dict(self.payload, **{field: value})).restore("")["preferences"], [])
        self.assertFalse(first.restore("清除我的偏好")["preferences"])

    def test_compaction(self):
        run = Run(self.payload, AsyncMock(), asyncio.Event())
        run.state = {"checkpoint": {"constraints": ["不得改价"], "evidence": [["1", "abc"]]}}
        events = [{"role": "system", "content": "rules"}, {"role": "tool", "content": "q" * 5000}]
        events.extend({"role": "user", "content": str(i)} for i in range(8))
        asyncio.run(run._maybe_compact(events, 1000))
        self.assertLess(len(events[1]["content"]), 650)
        self.assertEqual(run.journal.restore("")["checkpoint"], run.state["checkpoint"])
        self.assertEqual(events[-1]["content"], "7")

    def test_rule_diff(self):
        cases = [dict(id="a", input=1, expected=True), dict(id="b", input=2, expected=False)]
        report = compare_policies(cases, lambda _: False, lambda _: True)
        self.assertTrue(report["blocked"])
        self.assertEqual([d["change"] for d in report["cases"]], ["fixed", "regressed"])
        self.assertFalse(report["automatic_publish"])


if __name__ == "__main__":
    unittest.main()
