"""Synthetic fixtures only. No network, database or live model required."""

import unittest
from types import SimpleNamespace

from queries import concepts, delivery_reviews, filters, grouped, plan
from workflow import compare, diagnose, select_ticket, validate


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.ticket = dict(kind="price", dimensions=[["规格", "容量", "A", "B"]])
        self.rows = [
            dict(stage="updated", tier=tier, terms={"销售价": "8.30", "折扣": "1.15"})
            for tier in ("普通", "88VIP", "首单")
        ]
        self.events = []

    def state(self):
        return diagnose(self.ticket, self.events, self.rows)

    def act(self, key):
        validate(self.state(), key, "", "")
        self.events.append(dict(operation=key))

    def test_exact_ticket(self):
        self.assertEqual(select_ticket("工单 demo-test9"), "DEMO-TEST9")
        with self.assertRaises(ValueError):
            select_ticket("DEMO-A 与 DEMO-B")

    def test_transition(self):
        self.assertEqual(self.state()["recommendation"], "attribute")
        self.assertEqual(self.state()["prices"], [])
        with self.assertRaises(ValueError):
            self.act("agree")
        self.act("match")
        self.assertEqual(len(self.state()["prices"]), 3)
        self.act("disagree")
        with self.assertRaises(ValueError):
            self.act("ignore")
        self.act("back")
        self.act("agree")
        self.act("ignore")
        self.assertEqual(self.state()["state"], "closed")
        self.act("restart")
        self.assertFalse(self.state()["prices"])

    def test_no_tier_substitution(self):
        self.rows.pop()
        self.act("match")
        self.assertEqual([a["key"] for a in self.state()["actions"]], ["escalate"])

    def test_reason_required(self):
        self.assertRaises(ValueError, validate, self.state(), "product", "", "")
        self.assertRaises(ValueError, validate, self.state(), "attribute", "其他", "  ")
        self.assertEqual(validate(self.state(), "attribute", "其他", "独立复核"), "独立复核")

    def test_match_only(self):
        self.ticket.update(kind="match", dimensions=[["商品", "型号", "A", "B"]])
        self.assertEqual(self.state()["recommendation"], "product")
        self.act("match")
        self.assertEqual(self.state()["state"], "closed")
        self.assertFalse(self.state()["prices"])

    def test_decimal_and_missing_prior(self):
        row = compare(self.rows)[0]
        self.assertEqual(row["amount"], "7.15")
        self.assertIsNone(row["difference"])
        self.rows[0]["terms"]["折扣"] = "9.00"
        with self.assertRaises(ValueError):
            compare(self.rows)

    def test_filters(self):
        self.assertEqual(
            filters("SKU 42 店铺 2 金卡 小程序"),
            dict(sku_id=42, store_id=2, tier="金卡", channel_name="小程序"),
        )
        self.assertRaises(ValueError, filters, "SKU 1 与 SKU 2")

    def test_ambiguous_keys(self):
        for q in ["SH-1 SH-2", "SH-1 DEMO-Q", "DEMO-Q 获知时间 1月"]:
            with self.assertRaises(ValueError):
                plan(None, "demo", SimpleNamespace(role="channel", query=q, known_at=None))

    def test_periods_do_not_cross_domains(self):
        rows = [dict(period="2025-02"), dict(period="2026-01")]
        db = SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchall=lambda: rows))
        for role, text, domain in (("cost", "优惠", "cn"), ("fulfillment", "Olist", "br")):
            result = grouped(db, role, text)
            self.assertEqual(result["range_" + domain], ["2025-02", "2026-01"])
            self.assertFalse(result["range_br" if domain == "cn" else "range_cn"])

    def test_review_comparison_rejects_ambiguous_slice(self):
        for q in ("Olist 2020-01", "Olist SP 2020-01 同比", "Olist SP 2020-01 1分", "Olist SP RJ 2020-01"):
            self.assertRaises(ValueError, delivery_reviews, None, q)

    def test_granularity(self):
        records = [
            dict(title="交易 / 测试量", ref="leaf", kind="metric", parent_ref="group", digest="a"),
            dict(title="交易", ref="group", kind="family", parent_ref="group", digest="b"),
        ]
        db = SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchall=lambda: records))
        self.assertEqual(concepts(db, "product", "测试量口径"), {"leaf": "a"})
        self.assertEqual(concepts(db, "product", "测试量同组对比"), {"group": "b"})


if __name__ == "__main__":
    unittest.main()
