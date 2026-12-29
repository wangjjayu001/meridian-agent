import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import config, facts


class SessionPanelTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.enterContext(patch.object(config, "DATA_DIR", root))
        p = root / "providers"
        p.mkdir()
        (p / "panels.json").write_text(
            json.dumps(
                {"s": {"a": dict(version=2, role="test", provider="facts", panel="sample", store="k")}}
            )
        )
        (p / "facts.json").write_text(json.dumps(dict(space="s", store="k", agents=dict(test="a"))))
        self.req = dict(
            space="s",
            agent="a",
            version=2,
            principal=1,
            session="x",
            action="get",
            item="",
            values={},
            revision=0,
            canAct=False,
        )

    async def test_rejects_other_agent_space_or_version(self):
        with patch.object(facts, "send") as send:
            for update in (
                dict(space="bad"),
                dict(agent="other"),
                dict(version=1),
                dict(action="approve"),
                dict(session=""),
            ):
                with self.assertRaises(ValueError):
                    await facts.panel({**self.req, **update})
            send.assert_not_called()

    async def test_ignores_client_target_and_hides_actions(self):
        with patch.object(facts, "send", return_value=dict(actions=[1])) as send:
            response = await facts.panel(dict(self.req, provider="other", panel="spoof"))
            self.assertEqual(send.call_args.args[-1]["panel"], "sample")
            self.assertEqual(response["actions"], [])

    def test_names_do_not_grant_tools(self):
        self.assertIsNone(
            facts.verifier(dict(space_id="s", agent=dict(identifier="commerce-channel", id="copy")))
        )
