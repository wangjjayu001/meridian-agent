"""Bounded PostgreSQL plans. No user-supplied identifiers or SQL fragments."""

import re
from datetime import datetime, timezone

from workflow import compare, diagnose, select_ticket, validate


def history(db, ticket, tenant, user):
    return db.execute(
        """SELECT seq,operation,reason,created FROM review
        WHERE tenant=%s AND principal=%s AND ticket=%s ORDER BY seq""",
        (tenant, user, ticket),
    ).fetchall()


def quotes(db, t, valid, known):
    return db.execute(
        """SELECT DISTINCT ON (tier,stage) stage,tier,terms,valid_from,known_at
        FROM quote WHERE ticket=%s AND sku=%s AND region=%s AND valid_from<=%s AND known_at<=%s
        ORDER BY tier,stage,valid_from DESC, known_at DESC""",
        (t["code"], t["outside_sku"], t["region"], valid, known),
    ).fetchall()


def get_ticket(db, code):
    t = db.execute("SELECT * FROM ticket WHERE code=%s", (code,)).fetchone()
    if not t:
        raise ValueError("没有对应工单，不可套用相似工单结论")
    return t


def work(db, tenant, req):
    from workflow import LABELS

    ticket = get_ticket(db, req.code)
    events = history(db, req.code, tenant, req.principal)
    now = datetime.now(timezone.utc)
    evidence = quotes(db, ticket, now, now)
    state = diagnose(ticket, events, evidence)
    if req.action != "get":
        if req.seq != len(events):
            raise ValueError("复核记录有更新，请刷新工单")
        reason = validate(state, req.action, req.reason, req.detail)
        events.append(
            db.execute(
                """INSERT INTO review(tenant,principal,ticket,seq,operation,reason,session_ref)
            VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING seq,operation,reason,created""",
                (
                    tenant,
                    req.principal,
                    req.code,
                    req.seq + 1,
                    req.action,
                    reason,
                    getattr(req, "session", None),
                ),
            ).fetchone()
        )
        state = diagnose(ticket, events, evidence)
    return dict(
        ticket=ticket,
        **state,
        labels=LABELS,
        history=events,
        tickets=db.execute(
            "SELECT code,kind,origin FROM ticket ORDER BY kind='price' DESC,code LIMIT 50"
        ).fetchall(),
    )


def concepts(db, role, q):
    # A comparison expands one family. An isolated definition must not silently import sibling metrics.
    refs = []
    for pattern, ref in [
        ("晚到|签收|Olist", "basis-late"),
        ("退款|售后|SH-", "basis-refund"),
        ("优惠|承担|补贴|分摊|SH-", "basis-subsidy"),
        ("净额|实收|卖出|销量|SH-", "basis-paid"),
        ("到手价|核价|首单|VIP|DEMO-P|立减", "basis-tier"),
    ]:
        if re.search(pattern, q, re.I):
            refs.append(ref)
    aliases = {
        "图文证据": "瑕疵|破损|成色|图文",
        "形态": "套装|礼盒|包装",
        "异常售卖": "临期|二手",
        "关联审核": "关联|匹配|DEMO-|规格|解绑",
    }
    records = db.execute(
        "SELECT ref,title,parent_ref,kind,digest FROM concept WHERE %s=ANY(roles)", (role,)
    ).fetchall()
    group = bool(re.search("哪些|对比|构成|一组|拆解|区分|归因|包含|全貌|分组|体系", q))
    scores = {}
    for r in records:
        if refs and r["kind"] == "metric" and not re.search("口径|定义|指标|拆解", q):
            continue
        leaf = r["title"].split("/")[-1].strip()
        if r["ref"] in refs or (leaf in aliases and re.search(aliases[leaf], q, re.I)):
            scores[r["ref"]] = 8
        if len(leaf) >= 2 and leaf.lower() in q.lower() and (group or r["kind"] != "family"):
            key = r["parent_ref"] if group and r["kind"] == "metric" else r["ref"]
            scores[key] = max(
                scores.get(key, 0),
                len(leaf) + int("/" in r["title"] and r["title"].split("/")[0].strip() in q) * 5,
            )
    ranked = sorted([r for r in records if r["ref"] in scores], key=lambda x: (-scores[x["ref"]], x["ref"]))
    if not group and ranked and ranked[0]["kind"] == "metric":
        ranked = [r for r in ranked if scores[r["ref"]] == scores[ranked[0]["ref"]]]
    return {r["ref"]: r["digest"] for r in ranked[:5]}


def playback(db, tenant, req, code):
    t = get_ticket(db, code)
    q = req.query
    if re.search("今天|此刻|实时|现时", q):
        raise ValueError("工单回放不能证明当前淘宝价格，缺授权实时快照")
    for key, pattern in (
        ("outside_sku", r"EXT-[A-Z0-9-]+"),
        ("inside_sku", r"INT-[A-Z0-9-]+"),
        ("region", r"华[东西南北中]-[A-Z0-9]+"),
    ):
        if any(value != t[key] for value in re.findall(pattern, q.upper())):
            raise ValueError("请求环境或规格与工单不一致，禁止借用其他快照")
    if "本轮" in q or "工作台" in q:
        if req.as_of or req.known_at or req.excluded:
            raise ValueError("本轮记录仅可查当前状态，历史时点请用工单回放")
        events = history(db, code, tenant, req.principal)
        now = datetime.now(timezone.utc)
        state = diagnose(t, events, quotes(db, t, now, now))
        return dict(
            case=code,
            scope="工作台个人复核轮次，未执行外部操作",
            current=state["outcome"],
            step=state["state"],
            prices=state["prices"],
            count=len(events),
        )
    now = datetime.now(timezone.utc)
    valid = req.as_of or now
    known = req.known_at or now
    events = []
    for e in db.execute(
        """SELECT ordinal,evidence,decision,valid_from,known_at FROM precedent
        WHERE ticket=%s AND valid_from<=%s AND known_at<=%s ORDER BY ordinal""",
        (code, valid, known),
    ):
        if e["ordinal"] != len(events) + 1 or e["evidence"] in req.excluded:
            break
        events.append(e)
    if not events:
        raise ValueError("该时点缺少完整的工单证据，不能核价。扩展工单请查询工作台本轮。")
    info = dict(
        scope=t["origin"] + "，回放时钟模拟，仅本工单",
        case=code,
        events=events,
        current=events[-1]["decision"],
        sku=t["outside_sku"],
        region=t["region"],
        source=t["source_at"],
    )
    if t["kind"] == "price" and len(events) >= 2:
        info.update(
            prices=compare(quotes(db, t, valid, known)),
            note="同环境更新价。反馈时会员和首单金额由差额反推，非独立观测；不可推广或代替实时权益",
        )
    return info


def filters(q):
    result = {}
    for name, pattern in [("sku_id", "sku|商品编号"), ("store_id", "店铺|店号|示例店")]:
        vals = set(re.findall("(?:" + pattern + r")[编号为是：:\s#]*(\d+)", q, re.I))
        if len(vals) > 1:
            raise ValueError("请限定一个 SKU 和一个店铺")
        if vals:
            result[name] = int(vals.pop())
    for name, pattern in [("channel_name", "小程序|App|官网|门店"), ("tier", "金卡|普通")]:
        vals = set(re.findall(pattern, q, re.I))
        if len(vals) > 1:
            raise ValueError("请指定一个渠道或会员等级")
        if vals:
            value = vals.pop()
            result[name] = "App" if value.lower() == "app" else value
    return result


def followup(groups):
    within = {r["same_channel"]: r for r in groups if r["same_store"]}
    if len(within) < 2:
        return "补样本", "同店对照组不全，暂不归责"
    same, other = [within[key]["same_reason_lines"] for key in (True, False)]
    if same and other:
        return "商品质检", "两组均有同因售后，建议复查商品批次和包装"
    if same:
        return "渠道排查", "仅同渠道出现同因历史记录，建议复查渠道承诺与履约"
    if other:
        return "跨渠道核查", "仅其他渠道出现同因记录，建议调取跨渠道证据"
    return "观察", "两组均未发现同因记录，保留观察"


def peer_groups(db, line, q):
    # Roll up claims before joining. Do not use subsequent outcomes, or count the anchor line itself.
    intervals = set(re.findall(r"(\d+)\s*天", q))
    if len(intervals) > 1 or (intervals and not intervals.issubset({"30", "60", "90"})):
        raise ValueError("对照期支持 30、60 或 90 天")
    days = int(next(iter(intervals), "90"))
    params = {**line, "days": days}
    sql = """WITH peers AS (
        SELECT line_id,store_id=%(store_id)s same_store,channel_name=%(channel_name)s same_channel
        FROM order_line WHERE sku_id=%(sku_id)s AND line_id<>%(line_id)s
        AND ordered_at >= %(requested_at)s - %(days)s * interval '1 day'
        AND ordered_at < %(requested_at)s
    ), flags AS (
        SELECT c.line_id, bool_or(c.reason=%(reason)s) same_reason
        FROM claim c JOIN peers p USING(line_id) WHERE c.requested_at < %(requested_at)s GROUP BY 1
    )
    SELECT p.same_store,p.same_channel,count(*) AS lines,count(f.line_id) AS claimed_lines,
        count(*) FILTER(WHERE f.same_reason) AS same_reason_lines
    FROM peers p LEFT JOIN flags f USING(line_id) GROUP BY 1,2 ORDER BY 1 DESC,2 DESC"""
    groups = db.execute(sql, params).fetchall()
    route, advice = followup(groups)
    return dict(
        route=route,
        advice=advice,
        days=days,
        cutoff=line["requested_at"],
        groups=groups,
        rule="以申请时点为界向前回看同 SKU，排除本行，以订单行为分母，售后按行去重。缺组表示无样本。仅为关联线索，不认定责任或推算真实发生率。",
    )


def claim(db, number, q):
    if re.search("淘宝|天猫|京东|88VIP|首单|Olist|实时|今天|银行到账|20[0-9]{2}[-年/]", q, re.I):
        raise ValueError("售后单仅支持人民币仿真单据全链路核对，不能证明银行到账或外部平台记录")
    anchor = db.execute("SELECT records FROM claim_anchor WHERE claim_id=%s", (number,)).fetchone()
    if not anchor or anchor["records"] != 1:
        raise ValueError("售后单不存在或有多笔退款，需逐笔核对")
    row = db.execute(
        """SELECT c.*,l.sku_id,l.store_id,l.channel_name,l.tier,l.qty,l.sku_spec,l.unit_price,l.discount,
        l.captured,l.refunded,l.net,l.ordered_at FROM claim c JOIN order_line l USING(line_id)
        WHERE claim_id=%s ORDER BY refund_id LIMIT 2""",
        (number,),
    ).fetchall()
    if len(row) != 1:
        raise ValueError("售后单不存在或有多笔退款，需逐笔核对")
    line = row[0]
    if any(line[k] != v for k, v in filters(q).items()):
        raise ValueError("单据与指定商品、店铺、渠道或等级冲突，拒绝串单")
    funds = db.execute(
        "SELECT funder,discount FROM funding WHERE line_id=%s ORDER BY funder", (line["line_id"],)
    ).fetchall()
    return dict(
        scope="人民币仿真 CNY，按售后单回查关联行，非银行结算",
        table="claim × order_line + funding",
        claim=line,
        funding=funds,
        peers=peer_groups(db, line, q)
        if re.search("质检|同款|相似|归因|复发|同店|同渠道|同商|对照|同类|同[ ]*SKU", q, re.I)
        else None,
        checks=dict(
            gross_to_paid=line["qty"] * line["unit_price"] - line["discount"] == line["captured"],
            split=sum(r["discount"] for r in funds) == line["discount"],
            net=line["captured"] - line["refunded"] == line["net"],
        ),
    )


def delivery_reviews(db, q):
    """Compare disjoint review cohorts. Missing dates are neither late nor on time."""
    months = re.findall(r"(20\d{2})[-年/](\d{1,2})(?:月)?", q)
    states = re.findall(r"(?<![a-zA-Z])([A-Z]{2})(?![a-zA-Z])", q)
    if (
        len(months) != 1
        or len(states) != 1
        or not 1 <= int(months[0][1]) <= 12
        or re.search(
            r"退款|售后|淘宝|实时|今天|人民币|国内|20\d\d[-年/]\d+[-月/]\d|环比|同比|仿真|店铺|SKU|渠道",
            q,
            re.I,
        )
    ):
        raise ValueError("评价对照需要 Olist、单个两位大写州代码和一个下单月份")
    if re.search(r"(?:[013-9]|[零一三四五六七八九])\s*[分星]|低于\s*2|小于\s*2|[<>]\s*2", q):
        raise ValueError("该对照仅支持订单平均评分不超过 2 分，不能替换阈值")
    period = f"{months[0][0]}-{int(months[0][1]):02d}"
    rows = db.execute(
        """WITH sample AS (
        SELECT CASE WHEN delivered_at IS NULL OR estimated_at IS NULL THEN '日期不全'
            WHEN delivered_at::date>estimated_at::date THEN '晚到' ELSE '按时' END AS cohort,review_avg
        FROM delivery WHERE state=%s AND ordered_at>=%s::date AND ordered_at<%s::date + interval '1 month')
        SELECT cohort,count(*) AS orders,count(review_avg) AS rated,
            count(*) FILTER (WHERE review_avg<=2) AS low,
            round(100.0 * count(*) FILTER (WHERE review_avg<=2) / NULLIF(count(review_avg),0),2) AS low_pct
        FROM sample GROUP BY cohort ORDER BY cohort""",
        (states[0], period + "-01", period + "-01"),
    ).fetchall()
    if not rows:
        raise ValueError("该州该月没有 Olist 样本，不能按零处理")
    return dict(
        scope="Olist 历史订单",
        table="br.dwd_order",
        order_month=period,
        state=states[0],
        cohorts=rows,
        rule="晚到看签收日是否晚于承诺日。低分为订单平均评分不超过 2 分，各组分母仅计有评分订单，日期不全单列。描述相关性，不推断原因。",
    )


def grouped(db, role, q):
    if re.search(
        "淘宝|88VIP|首单|天猫|京东|拼多多|直播|抖音|资质|证照|佣金|毛利|实时|今天|昨天|本月|本周|今年|最新|利润|工资|人工成本|兼职|ROI",
        q,
        re.I,
    ):
        raise ValueError("缺少对应渠道授权明细、权益、证照或成本台账，不能用其他样本替代")
    br = role == "fulfillment" and not re.search("退款|售后", q)
    f = filters(q)
    if br:
        if f:
            raise ValueError("Olist 不支持跨域套用店铺、商品、渠道或等级")
        state = re.search(r"(?<![A-Za-z])([A-Z]{2})(?![A-Za-z])", q)
        if state:
            f["state"] = state[1]
    elif re.search("渠道", q) and "channel_name" not in f and not re.search("全渠道", q):
        raise ValueError("请明确指定渠道，小程序、App、官网或门店")
    where = " AND ".join("l." + key + "=%s" for key in f) or "TRUE"
    if br:
        key = "delivery"
        sql = """SELECT to_char(l.ordered_at,'YYYY-MM') AS period,count(*) AS orders,
            count(*) FILTER (WHERE delivered_at IS NOT NULL AND estimated_at IS NOT NULL) AS comparable,
            count(*) FILTER (WHERE delivered_at::date>estimated_at::date) AS late,
            count(*) FILTER (WHERE delivered_at IS NULL) AS undelivered FROM delivery l"""
    elif role == "fulfillment":
        key = "refund"
        sql = """SELECT to_char(c.refunded_at,'YYYY-MM') AS period,count(*) AS events,sum(c.refund_amount) AS amount
            FROM claim c JOIN order_line l USING(line_id) WHERE c.refund_status='success' AND"""
    elif role == "cost":
        key = "cost"
        sql = """SELECT to_char(l.ordered_at,'YYYY-MM') AS period,f.funder,sum(f.discount) AS discount
            FROM funding f JOIN order_line l USING(line_id)"""
    else:
        key = "lines"
        if role == "product" and "sku_id" not in f:
            raise ValueError("请指定 SKU 编号")
        if role == "store" and "store_id" not in f:
            raise ValueError("请指定店铺编号")
        sql = """SELECT to_char(l.ordered_at,'YYYY-MM') AS period,l.sku_id,l.store_id,sum(qty) AS units,
            sum(captured) AS paid,sum(refunded) AS refunds,sum(net) AS net,sum(discount) AS discount FROM order_line l"""
    sql += (
        (" " if key == "refund" else " WHERE ")
        + where
        + " GROUP BY "
        + {"lines": "1,2,3", "cost": "1,2"}.get(key, "1")
        + " ORDER BY 1"
    )
    rows = db.execute(sql, list(f.values())).fetchall()
    import hashlib

    periods = [rows[0]["period"], rows[-1]["period"]] if rows else []
    return dict(
        source="OntoDataWorks / PostgreSQL",
        range_br=periods if br else [],
        range_cn=[] if br else periods,
        sql_sha256=hashlib.sha256(sql.encode()).hexdigest(),
        filters=f,
        **{key: rows},
    )


def plan(db, tenant, req):
    role, q = req.role, req.query
    if re.search("手机号|身份证|密码|密钥|私人地址|直接解绑|执行解绑|立即解绑|改价|打款", q):
        raise ValueError("只读核验，不返回个人信息或执行外部操作")
    code = select_ticket(q)
    ids = set(re.findall(r"(?<![A-Za-z0-9_-])SH-(\d+)(?![a-zA-Z0-9_-])", q, re.I))
    if len(ids) > 1 or (ids and code):
        raise ValueError("请仅核对一张单据")
    if ("业务时间" in q and not req.as_of) or ("获知时间" in q and not req.known_at):
        raise ValueError("时间格式不完整，须提供含时区的业务时间或获知时间")
    if role == "channel" and re.search("推广|试跑|误伤", q):
        controls = db.execute("SELECT code AS id,input,expected FROM trial ORDER BY code").fetchall()
        return dict(controls=controls)
    if code:
        if role not in ("channel", "price", "product"):
            raise ValueError("请使用渠道治理 Agent 复核工单")
        return dict(result=playback(db, tenant, req, code))
    if req.as_of or req.known_at:
        raise ValueError("双时间回放需要明确的工单编号")
    if ids:
        return dict(result=claim(db, int(ids.pop()), q))
    if re.search(r"SH-|工单", q, re.I):
        raise ValueError("请提供有效工单号，不可套用其他案例")
    if re.search("口径|如何定义|指标体系|有哪些指标|指标定义|如何拆解", q):
        return dict(result={"scope": "仅解释召回的口径，未核实业务数值"})
    if role in ("channel", "price") or (
        role == "product"
        and re.search(r"礼盒|包装|临期|二手|瑕疵|破损|赠品|套装|\d+\s*(?:GB|TB|ML|KG|L|G)", q, re.I)
    ):
        return dict(input_only=True)
    if role == "fulfillment" and re.search("低分|差评|评分|评价", q):
        if not re.search("Olist", q, re.I):
            raise ValueError("评价对照仅适用于明确指定的 Olist 历史样本")
        return dict(result=delivery_reviews(db, q))
    return dict(grouped=grouped(db, role, q))
