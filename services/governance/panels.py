"""Business-specific presenters. Session clients only receive text, tables and form data."""

from queries import claim
from workflow import LABELS


def table(title, headers, rows):
    return dict(title=title, columns=headers, rows=[[str(v) for v in row] for row in rows])


def channel_card(data):
    t = data["ticket"]
    kind = {"match": "匹配", "price": "价格", "other": "其他"}
    choices = [dict(id=x["code"], label=kind[x["kind"]] + "  " + x["code"]) for x in data["tickets"]]
    blocks = [
        dict(title="用户反馈", text=t["feedback"]),
        table(
            "请求环境",
            ["渠道", "区域", "站内 SKU", "站外 SKU", "来源"],
            [[t["channel"], t["region"], t["inside_sku"], t["outside_sku"], t["origin"]]],
        ),
    ]
    if t["kind"] != "other":
        blocks.append(
            table(
                "关联核对",
                ["维度", "核对项", "站内", "渠道", "判断"],
                [r + ["一致" if r[2] == r[3] else "冲突"] for r in t["dimensions"]],
            )
        )
        blocks.append(dict(title="初判建议", text=LABELS[data["recommendation"]] + "。" + data["reason"]))
    if data["prices"]:
        rows = []
        for p in data["prices"]:
            terms = p["terms"]
            formula = terms["销售价"] + "".join(" − " + k + v for k, v in terms.items() if k != "销售价")
            prior = p["prior"] or "缺失"
            if p["prior"] and p["tier"] != "普通":
                prior += "（反推）"
            rows.append([p["tier"], prior, p["amount"], p["difference"] or "未知", formula])
        blocks.append(table("同环境价格快照（元）", ["权益", "反馈时", "更新后", "差额", "计算明细"], rows))
    if data["history"]:
        blocks.append(
            table(
                "我的操作记录（UTC）",
                ["序号", "时间", "操作", "原因"],
                [
                    [
                        e["seq"],
                        e["created"].strftime("%Y-%m-%d %H:%M:%S"),
                        LABELS[e["operation"]],
                        e["reason"],
                    ]
                    for e in reversed(data["history"][-20:])
                ],
            )
        )
    actions = []
    for a in data["actions"]:
        fields = []
        if a["key"] in ("attribute", "product"):
            fields = [
                dict(
                    key="reason",
                    label="复核原因",
                    choices=list(data["reasons"]),
                    required=True,
                    initial=data["reason"] if data["recommendation"] == a["key"] else "",
                ),
                dict(key="detail", label="补充说明", when=dict(key="reason", equals="其他"), required=True),
            ]
        actions.append(
            dict(id=a["key"], label=a["label"], fields=fields, primary=a["key"] == data["recommendation"])
        )
    return dict(
        title="工单复核",
        description="仅记录本人的复核结论，不执行外部操作。" + t["source_at"],
        items=choices,
        item=t["code"],
        revision=len(data["history"]),
        blocks=blocks,
        actions=actions,
        status=data["outcome"],
    )


def product_card(db, req):
    if req.action != "get" or req.values:
        raise ValueError("仅支持查询")
    rows = db.execute(
        "SELECT claim_id,reason FROM claim_anchor WHERE records=1 ORDER BY cutoff DESC,claim_id DESC LIMIT 20"
    ).fetchall()
    items = [
        dict(id=f"SH-{r['claim_id']}/{d}", label=f"SH-{r['claim_id']} · {r['reason']} · {d} 天")
        for r in rows
        for d in (90, 60, 30)
    ]
    if not items:
        raise ValueError("暂无样本")
    item = req.item or items[0]["id"]
    if item not in {v["id"] for v in items}:
        raise ValueError("请在列表中选择有效单据")
    key, days = item.split("/")
    result = claim(db, int(key[3:]), "同款复发 " + days + "天")
    line = result["claim"]
    peers = result["peers"]
    blocks = [
        table(
            "售后锚点",
            ["申请时间", "SKU", "店铺", "渠道", "原因"],
            [[line["requested_at"], line["sku_id"], line["store_id"], line["channel_name"], line["reason"]]],
        ),
        table(
            "申请前 " + days + " 天",
            ["店铺", "渠道", "订单行", "有售后", "同因行"],
            [
                [
                    "同店" if g["same_store"] else "其他店",
                    "同渠道" if g["same_channel"] else "其他渠道",
                    g["lines"],
                    g["claimed_lines"],
                    g["same_reason_lines"],
                ]
                for g in peers["groups"]
            ],
        ),
        dict(title="判断边界", text=peers["rule"]),
    ]
    return dict(
        title="同款复发排查",
        description="人民币仿真数据，展示最近 20 张单条记录的售后单。其他单号可在对话中查询。",
        items=items,
        item=item,
        revision=0,
        actions=[],
        blocks=blocks,
        status=peers["route"] + "。" + peers["advice"],
    )
