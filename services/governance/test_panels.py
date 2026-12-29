import unittest
from types import SimpleNamespace

from panels import channel_card, product_card
from queries import followup
from workflow import diagnose


class PanelTests(unittest.TestCase):
    def test_routing(self):
        for a, b, expected in [(1, 1, "商品质检"), (1, 0, "渠道排查"), (0, 1, "跨渠道核查"), (0, 0, "观察")]:
            groups = [
                dict(same_store=True, same_channel=k, same_reason_lines=v) for k, v in [(True, a), (False, b)]
            ]
            self.assertEqual(followup(groups)[0], expected)
            self.assertEqual(followup(groups[:1])[0], "补样本")

    def test_cannot_write_through_readonly_panel(self):
        with self.assertRaises(ValueError):
            product_card(None, SimpleNamespace(action="approve"))

    def test_review_card_prevents_early_price_exposure(self):
        t = dict(
            code="EX",
            kind="price",
            origin="demo",
            feedback="sample",
            dimensions=[["规格", "尺寸", "S", "M"]],
            channel="x",
            region="x",
            inside_sku="A",
            outside_sku="B",
            source_at="demo",
        )
        card = channel_card(dict(ticket=t, tickets=[t], history=[], **diagnose(t, [], [])))
        self.assertNotIn("价格快照", str(card))
        self.assertEqual(card["revision"], 0)
        self.assertEqual({a["id"] for a in card["actions"]}, {"product", "attribute", "match"})
