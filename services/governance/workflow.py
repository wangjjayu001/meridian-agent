"""Channel workflow. Decisions are computed here, never inferred by the browser or an LLM."""

import re
from decimal import Decimal

LABELS = {
    "match": "关联一致",
    "attribute": "属性解绑",
    "product": "商品解绑",
    "agree": "当前价格一致",
    "disagree": "当前价格不一致",
    "ignore": "忽略",
    "back": "返回",
    "escalate": "转人工排查",
    "restart": "新建复核轮次",
}
REASONS = ("版本关联错误", "型号或商品主体不一致", "渠道信息互斥 / 不明确", "其他")
TIERS = ("普通", "88VIP", "首单")


def select_ticket(text):
    keys = set(re.findall(r"(?<![A-Za-z0-9_-])DEMO-[A-Za-z0-9_-]+", text.upper()))
    if len(keys) > 1:
        raise ValueError("一次只核验一个工单，请指定工单号")
    return next(iter(keys), None)


def association(t):
    diff = [item for item in t["dimensions"] if item[2] != item[3]]
    if any(r[0] == "商品" for r in diff):
        return "product", REASONS[1]
    if diff:
        return "attribute", REASONS[0]
    return "match", "商品及规格均一致"


def compare(rows):
    cards = []
    for tier in TIERS:
        by_stage = {r["stage"]: r["terms"] for r in rows if r["tier"] == tier}

        def payable(terms):
            if not terms or "销售价" not in terms:
                return None
            amount = Decimal(terms["销售价"]) - sum(Decimal(x) for k, x in terms.items() if k != "销售价")
            if amount < 0:
                raise ValueError("优惠总额异常，需复核")
            return amount

        latest = payable(by_stage.get("updated"))
        old = payable(by_stage.get("feedback"))
        if latest is None:
            continue
        cards.append(
            dict(
                tier=tier,
                terms=by_stage["updated"],
                amount=str(latest),
                prior=str(old) if old is not None else None,
                difference=str(latest - old) if old is not None else None,
            )
        )
    return cards


def diagnose(ticket, history, quotes):
    """Reduce the event stream, retaining earlier rounds for audit."""
    recommendation, reason = association(ticket)
    state = "other" if ticket["kind"] == "other" else "association"
    outcome = {"association": "待运营确认关联", "other": "缺少可访问性证据，需人工排查"}[state]
    review = None
    confirmation = None
    start = max((i + 1 for i, r in enumerate(history) if r["operation"] == "restart"), default=0)
    for event in history[start:]:
        op = event["operation"]
        if op in ("attribute", "product", "match"):
            review = event
            if op == "match" and ticket["kind"] == "price":
                state, outcome = "price", "关联已确认，请按同一请求环境核实当前站外价"
            else:
                state = "closed"
                outcome = (
                    "仅匹配问题，关联处理结束，无需核价"
                    if op == "match"
                    else "已记录" + LABELS[op] + "决定，未执行外部解绑"
                )
        elif op in ("agree", "disagree"):
            confirmation = op
            state = "decision"
            outcome = "当前价一致，保留历史差异" if op == "agree" else "当前价不一致，请转人工排查"
        elif op == "back":
            confirmation = None
            state, outcome = "price", "请重新确认当前站外价"
        elif op == "ignore":
            state, outcome = "closed", "当前价格一致，已记录忽略，历史差异保留"
        elif op == "escalate":
            state, outcome = "escalated", "已标记待人工排查，尚未向外部派单"
    prices = (
        compare(quotes) if review and review["operation"] == "match" and ticket["kind"] == "price" else []
    )
    actions = {
        "association": ["attribute", "product", "match"],
        "price": ["agree", "disagree"] if len(prices) == 3 else ["escalate"],
        "decision": ["ignore", "back"] if confirmation == "agree" else ["escalate", "back"],
        "other": ["escalate"],
        "escalated": ["restart"],
        "closed": ["restart"],
    }[state]
    if state == "price" and len(prices) < 3:
        outcome = "当前环境权益快照不完整，禁止推算或自动确认"
    return dict(
        state=state,
        outcome=outcome,
        actions=[dict(key=k, label=LABELS[k]) for k in actions],
        prices=prices,
        confirmation=confirmation,
        review=review,
        recommendation=recommendation,
        reason=reason,
        reasons=REASONS,
        route=["反馈分类", "场景分发"]
        + (["其他问题分析"] if ticket["kind"] == "other" else ["关联问题分析"])
        + (["价格问题分析"] if prices else [])
        + ["决策分析", "呈现交互"],
    )


def validate(state, action, reason, detail):
    if not any(a["key"] == action for a in state["actions"]):
        raise ValueError("当前阶段不允许此操作")
    if action in ("attribute", "product"):
        if not reason and state["recommendation"] == action:
            reason = state["reason"]
        if reason not in REASONS:
            raise ValueError("请先选择解绑原因")
        if reason == "其他":
            if not detail.strip():
                raise ValueError("其他原因必须填写具体说明")
            return detail.strip()[:240]
        return reason
    return "人工确认关联正确" if action == "match" else LABELS[action]
