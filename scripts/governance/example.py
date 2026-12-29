"""Write an entirely synthetic offline fixture. No network or platform changes."""

import argparse
import hashlib
from pathlib import Path
from uuid import UUID


def generate(destination, space, store):
    destination.mkdir(parents=True, exist_ok=False)
    docs = destination / "cards"
    docs.mkdir()
    content = "核价前必须确认关联。不同权益分别核算，不得跨环境补价。\n"
    digest = hashlib.sha256(content.encode()).hexdigest()
    (docs / "basis-tier.md").write_bytes(content.encode())
    # Only the synthetic dataset below is interpolated. No external input becomes SQL.
    sql = f"""
BEGIN;
SET LOCAL search_path=meridian_gov,pg_catalog;
INSERT INTO concept VALUES ('basis-tier','basis-tier','分权益核验','rule',
    ARRAY['channel','price'],'{digest}','{content}','test','synthetic');
INSERT INTO ticket VALUES ('DEMO-P1','price','示例价格反馈','示例渠道','A','INT-A','EXT-B',
    '合成案例','[["规格","包装","单件","套装"]]','synthetic','{{"product":"示例商品"}}');
INSERT INTO precedent VALUES
    ('DEMO-P1',1,'example-1','2025-01-01 00:00Z','2025-01-01 01:00Z','包装冲突，等待人工复核'),
    ('DEMO-P1',2,'example-2','2025-01-02 00:00Z','2025-01-02 01:00Z','本单已确认关联，可核价');
INSERT INTO quote
    SELECT 'DEMO-P1','EXT-B','A','updated',tier,
        jsonb_build_object('销售价','20.00','优惠',amount),
        '2025-01-02 00:00Z'::timestamptz,'2025-01-02 01:00Z'::timestamptz
    FROM (VALUES ('普通','2.00'),('88VIP','3.00'),('首单','5.00')) tiers(tier,amount);
COMMIT;
"""
    (destination / "synthetic.sql").write_text(sql, encoding="utf8")
    print(
        f"Upload cards to store {store} in space {space}. Apply synthetic.sql only in an empty test schema."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("space", type=UUID)
    parser.add_argument("store", type=UUID)
    args = parser.parse_args()
    generate(args.destination, args.space, args.store)
