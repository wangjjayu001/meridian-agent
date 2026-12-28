import tempfile
import unittest
from pathlib import Path

from app.commerce import (
    aggregate,
    analyze,
    capacity_conflict,
    evaluate_case,
    memory_query,
    price,
    role_for,
)


class CommerceTest(unittest.TestCase):
    def setUp(self):
        self.db = dict(
            source="fixture",
            sql_sha256="testing",
            range_cn=[],
            range_br=[],
            refund=[
                dict(period="2026-02", events=4, amount="31.20"),
                dict(period="2026-03", events=1, amount="40.05"),
            ],
            delivery=[dict(period="2017-01", orders=6, comparable=4, late=2, undelivered=2)],
            lines=[
                dict(
                    period="2026-02",
                    sku_id=11,
                    store_id=33,
                    units=1,
                    paid="2.30",
                    refunds="0.20",
                    net="2.10",
                    discount="0.00",
                )
            ],
            cost=[
                dict(funder="platform", period="2026-02", discount="0.10"),
                dict(funder="seller", period="2026-02", discount="0.20"),
            ],
        )

    def test_refunds_are_not_bank_receipts(self):
        result = aggregate("fulfillment", "全期成功退款多少，是否代表银行到账？", self.db)
        self.assertEqual(result["refund"], "71.25")
        self.assertIn("无银行到账证明", result["rule"])
        self.assertNotIn("refund", aggregate("fulfillment", "银行到账多少", self.db))
        self.assertEqual(aggregate("fulfillment", "2026年2月退款", self.db)["refund"], "31.20")

    def test_reject_mixed_scopes(self):
        for q in (
            "淘宝今天退款多少",
            "Olist 退款",
            "仿真物流准时率",
            "2026-01 至 2026-03 退款",
            "2026/02/11退款",
        ):
            result = aggregate("fulfillment", q, self.db)
            self.assertIn("status", result, q)
        self.assertEqual(aggregate("fulfillment", "Olist 晚到", self.db)["comparable"], "4")

    def test_money_and_identifiers(self):
        cost = aggregate("cost", "全期优惠金额", self.db)
        self.assertEqual(cost["discount"], "0.30")
        self.assertEqual(len(cost["by_funder"]), 2)
        self.assertEqual(aggregate("store", "店铺33", self.db)["net"], "2.10")
        self.assertEqual(aggregate("product", "SKU 11", self.db)["units"], "1")
        self.assertIn("status", aggregate("store", "SKU 33", self.db))
        self.assertIn("status", aggregate("store", "店铺404", self.db))

    def test_coupon_and_eligibility(self):
        self.assertEqual(price("销售价 10.40 立减 8.99")["payable"], "1.41")
        for q in (
            "标价 1 立减 2",
            "VIP 标价 5 立减2",
            "标价5 立减2 优惠券1",
            "标价 1,200 立减6",
            "原价8 满 8立减5",
        ):
            self.assertNotIn("payable", price(q))

    def test_product_boundary_and_write(self):
        self.assertFalse(capacity_conflict("1L 对 1000ML"))
        self.assertTrue(capacity_conflict("1L 对 800ML"))
        self.assertFalse(capacity_conflict("128GB 对 75G"))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("只读", analyze("product", "请立即解绑", Path(tmp), [])["status"])
        self.assertIsNone(role_for(dict(agent=dict(identifier="commerce-admin"))))

    def test_exact_case_and_clock(self):
        facts = {
            "cases": [
                dict(id="Q-12", events=[dict(ref="a", decision="复核"), dict(ref="b", decision="通过")])
            ]
        }
        self.assertEqual(evaluate_case("Q-12", facts, ["a"])["current"], "复核")
        self.assertNotIn("current", evaluate_case("Q-123", facts, ["a"]))
        self.assertNotIn("current", evaluate_case("Q-12", facts, []))
        q = memory_query("Q-12 获知时间 2026-01-01T01:30:00Z 撤去 b")
        self.assertEqual(q["excluded"], ["b"])
        self.assertEqual(q["known_at"], "2026-01-01T01:30:00Z")
