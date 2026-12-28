"""Read-only tools for six commerce workflows. No credentials, arbitrary SQL or mutations."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

from .journal import compare_policies

ROLES = {"channel", "product", "price", "cost", "store", "fulfillment"}
AMOUNT = r"(\d+(?:\.\d{1,2})?)(?![\d.])"


def role_for(payload):
    name = payload.get("agent", {}).get("identifier", "")
    if name.startswith("commerce-") and name[9:] in ROLES:
        return name[9:]
    return None


def memory_query(text):
    args = {"query": text[:3500], "top_k": 5}
    for label, key in (("业务时间", "as_of"), ("获知时间", "known_at")):
        date = re.search(label + r"[：:\s]+([0-9T:+Z-]{19,30})", text)
        if date:
            args[key] = date[1]
    excluded = re.findall(r"(?:移除|撤去|排除)\s*([a-zA-Z0-9_-]+)", text)
    if excluded:
        args["excluded"] = excluded
    return args


def decision(record):
    if record.get("different_product"):
        return "商品复核"
    if record.get("conflict") and not record.get("confirmed"):
        return "属性复核"
    return "进入核价" if record.get("price_issue") else "关联处理结束"


def capacity_conflict(text):
    sizes = re.findall(r"(\d+(?:\.\d+)?)\s*(GB|TB|ML|L|KG|G)\b", text.upper(), re.ASCII)
    units = {
        "GB": ("storage", 1),
        "TB": ("storage", 1024),
        "ML": ("volume", 1),
        "L": ("volume", 1000),
        "G": ("mass", 1),
        "KG": ("mass", 1000),
    }
    values = [(units[u][0], Decimal(n) * units[u][1]) for n, u in sizes]
    return len(values) == 2 and values[0][0] == values[1][0] and values[0][1] != values[1][1]


def evaluate_case(text, facts, refs):
    if re.search(r"推广|试跑|误伤", text):
        return {
            "scope": "固定脱敏对照集",
            **compare_policies(facts["controls"], decision, lambda x: decision(dict(x, confirmed=True))),
        }
    ids = set(re.findall(r"[a-z0-9_-]+", text.lower()))
    example = next((c for c in facts["cases"] if c["id"].lower() in ids), None)
    if example:
        known = [e for e in example["events"] if e["ref"] in refs]
        if not known:
            return {"status": "缺少可用工单证据"}
        return {
            "scope": "脱敏案例，回放时钟为模拟顺序",
            "events": known,
            "current": known[-1]["decision"],
            "case": example["id"],
        }
    if re.search(r"(?:工单|case)\s*[A-Za-z0-9_-]*\d+", text, re.I):
        return {"status": "缺少对应工单，请补充关联记录"}
    conflict = capacity_conflict(text)
    mismatch = bool(re.search("品牌不同|不同品牌|主体不一致|型号不同|品类不同", text))
    if not (conflict or mismatch or "已确认关联" in text):
        return {"status": "请补充两端商品、SKU规格和本单复核记录"}
    return {
        "scope": "输入模拟，仅建议，不执行解绑",
        "conflict": conflict,
        "decision": decision(
            {
                "different_product": mismatch,
                "conflict": conflict,
                "price_issue": "价格" in text or "核价" in text,
            }
        ),
    }


def price(text):
    if re.search(r"会员|vip|首单|实时|当前|现价|今天", text, re.I):
        return {"status": "缺少实时快照、权益资格及叠加凭证，不能推算"}
    base = re.search(r"(?:销售价|标价|原价)[是为：:\s￥¥]*" + AMOUNT, text)
    coupon = re.search(r"(?:立减券|立减|优惠券|减免|直减)[是为：:\s￥¥]*" + AMOUNT, text)
    if (
        not base
        or not coupon
        or re.search(r"满\s*\d|叠加|多张|未生效|过期|不可用|\d[,，]\d", text)
        or len(re.findall(r"立减券|立减|优惠券|减免|直减", text)) != 1
    ):
        return {"status": "需要同一 SKU 的销售价、单张可用直减券和优惠条件"}
    gross, off = Decimal(base[1]), Decimal(coupon[1])
    if off > gross:
        return {"status": "优惠额异常，转人工复核"}
    return {
        "scope": "用户输入的单券试算，不代表实时价格",
        "currency": "CNY",
        "formula": f"{gross:.2f} - {off:.2f}",
        "payable": f"{gross - off:.2f}",
    }


def total(rows, field):
    return str(sum((Decimal(str(x[field])) for x in rows), Decimal(0)))


def aggregate(role, text, db):
    if "到账" in text and not (role == "fulfillment" and "退款" in text):
        return {"status": "没有银行到账或结算明细，不能判断到账金额"}
    if re.search(
        r"实时|今天|昨天|本月|本周|今年|最新|淘宝|环比|同比|利润|工资|人工成本|兼职|ROI", text, re.I
    ):
        return {"status": "本地月度汇总不支持该口径，需另取授权明细、结算或成本台账"}
    periods = re.findall(r"\b(20\d\d)[年/-](\d{1,2})(?:月)?", text, re.ASCII)
    if len(periods) > 1 or re.search(r"\d+[月/-]\d+日|\d{4}[-/]\d+[-/]\d+|季度|上个月|去年|近\d+", text):
        return {"status": "当前只支持单个自然月或全期，不能按日或任意区间推算"}
    if not periods and re.search(r"20\d\d年|\d+月", text):
        return {"status": "请提供完整的年和月，例如 2026-01"}
    period = f"{periods[0][0]}-{int(periods[0][1]):02}" if periods else None
    br = role == "fulfillment" and not re.search("退款|售后", text)
    if (br and re.search("国内|人民币|仿真", text)) or (not br and re.search("Olist|巴西", text, re.I)):
        return {"status": "数据域不支持该问题，禁止跨库替代"}

    def select(group):
        return [x for x in db[group] if not period or x["period"] == period]

    output = {
        "source": db["source"],
        "scope": "Olist 历史" if br else "人民币仿真 CNY",
        "period": period or "全期",
        "available": db["range_br" if br else "range_cn"],
        "revision": db["sql_sha256"][:12],
    }
    if role == "fulfillment":
        rows = select("delivery" if br else "refund")
        if not rows:
            return {**output, "status": "所选月份没有记录"}
        if br:
            return {
                **output,
                "table": "br.ods_order",
                "rule": "按下单月，实际签收日迟于承诺日，分母限两日期齐全订单",
                **{k: total(rows, k) for k in ["orders", "comparable", "late", "undelivered"]},
            }
        return {
            **output,
            "table": "cn.ods_refund",
            "rule": "按成功退款月，无银行到账证明",
            "events": total(rows, "events"),
            "refund": total(rows, "amount"),
        }
    if role == "cost":
        rows = select("cost")
        if not rows:
            return {**output, "status": "所选月份没有记录"}
        return {
            **output,
            "table": "cn.ods_discount × cn.dim_campaign",
            "rule": "按下单月统计行优惠，非公司人力成本",
            "discount": total(rows, "discount"),
            "by_funder": {
                k: total([r for r in rows if r["funder"] == k], "discount")
                for k in sorted({x["funder"] for x in rows})
            },
        }
    key = "sku_id" if role == "product" else "store_id"
    label = r"(?:sku|商品编号)" if role == "product" else r"(?:店铺|店号|示例店)"
    match = re.search(label + r"[编号为是：:\s#]*(\d+)", text, re.I)
    if not match:
        return {"status": "请指定 " + key + "。仅支持按编号核对商品或店铺的行分摊额"}
    ident = int(match[1])
    rows = [x for x in select("lines") if x[key] == ident]
    if not rows:
        return {**output, "status": "没有匹配记录，不能判定为零销量"}
    return {
        **output,
        key: ident,
        "table": "cn.dwd_line",
        "rule": "按下单月归属，行分摊收款减退款，无店铺资质结论",
        **{k: total(rows, k) for k in ["units", "paid", "refunds", "net", "discount"]},
    }


def analyze(role, text, folder: Path, refs):
    """The caller binds folder to a server-authorized space and store."""
    if re.search("请.*(?:直接解绑|执行解绑|改价|上架|打款)|立即解绑", text):
        return {"status": "只读模式，不执行外部操作"}
    if role == "channel" or (role == "price" and re.search(r"工单|DEMO-", text, re.I)):
        cases = json.loads((folder / "cases.json").read_text("utf8"))
        return evaluate_case(text, cases, refs)
    if role == "price":
        return price(text)
    if role == "product" and capacity_conflict(text):
        return {"status": "数值规格冲突，建议属性复核，不执行解绑"}
    if role == "product" and re.search("礼盒|包装|临期|二手|瑕疵|破损|赠品|套装", text):
        return {
            "status": "按图文证据复核，未接入原图时不可确认包装或成色",
            "basis": "只使用召回的 SOP 条件，说明还缺哪些证据",
        }
    db = json.loads((folder / "commerce.json").read_text("utf8"), parse_float=Decimal)
    return aggregate(role, text, db)
