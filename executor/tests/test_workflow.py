"""Exercise the real read-only workflow in a disposable executor with no network."""

import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from app import config, facts, llm, recall
from app.agent import Run


async def exercise(folder, permitted):
    root = Path(folder)
    store = root / "memory" / "demo" / "price"
    store.mkdir(parents=True)
    (store / "example.md").write_text("销售价立减后的到手价需按条件核对", encoding="utf8")
    p = dict(
        agent=dict(id=1, identifier="commerce-price"),
        user_id=5,
        space_id="demo",
        session_id="test",
        models=[dict(ref="mock/offline")],
        memory_enabled=True,
        builtin_tools=[],
        workspace_dir=str(root / "workspace"),
        memory_stores=[dict(id="price", name="test", dir=str(store), access="ro")],
    )
    (root / "providers").mkdir()
    (root / "providers/facts.json").write_text('{"space":"demo","agents":{"price":1}}')
    docs = [dict(store_id="price", doc_id=1, path="/example.md")]
    with (
        patch.object(config, "DATA_DIR", root),
        patch.object(facts, "snapshot", return_value={"allowed": {}, "input_only": True}),
        patch.object(recall.knowledge, "dense_search", side_effect=TimeoutError()),
        patch.object(llm, "chat", side_effect=llm.LLMError("offline")) as model,
    ):
        emit = AsyncMock()
        with patch.object(recall, "authorized", side_effect=[docs, docs if permitted else []]):
            run = Run(p, emit, asyncio.Event())
            status, err = await run.execute([], "销售价 9.99 元，立减 1.50 元")
            if permitted:
                assert (
                    status == "success" and "只读工具结果" in run.final_text and "8.49" in run.final_text
                ), (status, err)
                assert model.call_count == 1
                assert not any(c.args[0]["type"] == "model" for c in emit.call_args_list)
            else:
                assert status == "failed" and not run.final_text and model.call_count == 0, (status, err)


class WorkflowTest(unittest.TestCase):
    def test_model_unavailable(self):
        with TemporaryDirectory() as tmp:
            asyncio.run(exercise(tmp, True))

    def test_revocation_between_tools(self):
        with TemporaryDirectory() as tmp:
            asyncio.run(exercise(tmp, False))
