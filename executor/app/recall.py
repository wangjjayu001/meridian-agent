"""Shared, permission-scoped retrieval for workbench and executor."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache

import httpx

from . import config, knowledge

ID = re.compile(r"^[\w-]{1,80}$")
TIME_MAX = float("inf")


def instant(value, default):
    if not value:
        return default
    value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        raise ValueError("时间必须带时区")
    return value.timestamp()


def terms(text: str) -> Counter:
    tokens = Counter()
    for word in re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", text.lower()):
        if word.isascii():
            tokens[word] += 1
        else:
            tokens.update(word[i : i + 2] for i in range(len(word) - 1))
    return tokens


async def authorized(payload: dict, ids: list[str]) -> list[dict]:
    bound = {s["id"] for s in payload.get("memory_stores", [])}
    if not ids or not set(ids).issubset(bound):
        raise ValueError("未关联的记忆库")
    internal = payload.get("internal") or {}
    base = (internal.get("backend_url") or config.BACKEND_URL).rstrip("/")
    async with httpx.AsyncClient(timeout=8) as client:
        response = await client.post(
            base + "/api/internal/memory/scope",
            headers={
                "X-Internal-Token": internal.get("token") or config.INTERNAL_TOKEN,
                "X-Space-Id": payload["space_id"],
            },
            json={"principal": payload.get("user_id"), "storeIds": ids},
        )
        response.raise_for_status()
        result = response.json()
        if result.get("code") != 0:
            raise ValueError("记忆授权不可用")
        return result["data"]


def visible_events(events, as_of, known_at, excluded):
    """Traverse dependencies in topological order. A revoked parent also removes its effects."""
    visible = {}
    for e in events:
        if e["id"] in excluded or e.get("revoked"):
            continue
        if not instant(e.get("valid_from"), -TIME_MAX) <= as_of < instant(e.get("valid_to"), TIME_MAX):
            continue
        if not instant(e.get("recorded_at"), -TIME_MAX) <= known_at < instant(e.get("replaced_at"), TIME_MAX):
            continue
        if all(parent in visible for parent in e.get("requires", [])):
            visible[e["id"]] = e
    return visible


@lru_cache(maxsize=512)
def _read_small(root, relative, _version):
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or "_index" in path.parts:
        raise ValueError("无效文档路径")
    raw = path.read_bytes()
    return raw.decode("utf8"), hashlib.sha256(raw).hexdigest()


def catalog(request):
    space = request["space_id"]
    stores = set(request["store_ids"])
    if not all(ID.fullmatch(x) for x in [space, *stores]):
        raise ValueError("无效空间或库标识")
    now = datetime.now(timezone.utc).timestamp()
    as_of = instant(request.get("as_of"), now)
    known = instant(request.get("known_at"), now)
    omitted = set(request.get("excluded") or [])
    docs = {}
    roots = {sid: (config.DATA_DIR / "memory" / space / sid).resolve() for sid in stores}
    exact_cases = set()
    total = 0
    for d in request["documents"]:
        sid = d["store_id"]
        if sid not in stores:
            continue
        root = roots[sid]
        relative = d["path"].lstrip("/")
        path = root / relative
        try:
            stat = path.stat()
        except OSError:
            continue
        size = stat.st_size
        total += size
        if size > 5_242_880 or total > 32_000_000:
            raise ValueError("检索范围过大，请缩小范围或拆分文档")
        try:
            read = _read_small if size < 32768 else _read_small.__wrapped__
            content, sha = read(root, relative, (stat.st_mtime_ns, stat.st_ino, stat.st_ctime_ns, size))
        except (OSError, UnicodeError):
            continue
        ref = path.stem if path.suffix.lower() == ".md" else f"{sid}:{d['doc_id']}"
        if "digests" in request and request["digests"].get(ref) != sha:
            continue
        if ref in omitted:
            continue
        docs[sid, d["doc_id"]] = dict(d, evidence=ref, revision=sha[:12], sha=sha, content=content)
    for sid in stores:
        policy = config.DATA_DIR / "governance" / space / (sid + ".json")
        if not policy.is_file():
            if request.get("as_of") or request.get("known_at"):
                docs = {k: v for k, v in docs.items() if k[0] != sid}
            continue
        rules = json.loads(policy.read_text("utf8"))
        # Missing or edited source files invalidate any dependent decisions.
        for event in rules["events"]:
            if event.get("case") and re.search(
                r"(?<![a-z0-9_-])" + re.escape(event["case"]) + r"(?![a-z0-9_-])", request["query"], re.I
            ):
                exact_cases.add((sid, event["case"]))
        matches = {d["sha"]: d for d in docs.values() if d["store_id"] == sid}
        active = visible_events([e for e in rules["events"] if e["sha256"] in matches], as_of, known, omitted)
        for key, d in list(docs.items()):
            if key[0] != sid:
                continue
            event = active.get(d["evidence"])
            if not event or event["sha256"] != d["sha"]:
                del docs[key]
            else:
                d["case"] = event.get("case")
                d["validation"] = bool(rules.get("validation"))
                d["valid_from"] = event.get("valid_from", "")
                d["recorded_at"] = event.get("recorded_at", "")
    if exact_cases:
        return {k: d for k, d in docs.items() if (k[0], d.get("case")) in exact_cases}
    return docs


def lexical_rank(query, chunks):
    frequencies = [terms(c["text"]) for c in chunks]
    df = Counter(term for row in frequencies for term in row)
    lengths = [sum(row.values()) for row in frequencies]
    avg = sum(lengths) / max(1, len(lengths)) or 1
    q = terms(query)
    for hit, freq, n in zip(chunks, frequencies, lengths):
        hit["lexical"] = sum(
            math.log(1 + (len(chunks) - df[t] + 0.5) / (df[t] + 0.5))
            * freq[t]
            * 2.2
            / (freq[t] + 1.2 * (0.25 + 0.75 * n / avg))
            for t in q
            if freq[t]
        )
        hit["exact"] = any(
            t in query.lower() for t in (hit["evidence"].lower(), (hit.get("case") or "\0").lower())
        )
    return sorted((h for h in chunks if h["lexical"]), key=lambda x: -x["lexical"])


def unsupported(query, hits):
    if not hits:
        return "无可用证据"
    if not any(h["exact"] or h["lexical"] for h in hits[:5]) and hits[0]["cosine"] < 0.56:
        return "缺少相关证据"
    if all(h.get("validation") for h in hits[:5]):
        if re.search(r"手机号码?|工号|身份证|密码|密钥|私人地址", query):
            return "知识库不提供个人信息或凭据"
        if re.search(r"实时|今天|此刻|本周|实际投放|真实.*(?:金额|总额|工资|利润)", query):
            return "需要授权的实时数据源"
        if re.search(r"会员|VIP|首单", query, re.I) and re.search(r"多少|几元|具体|精确", query):
            return "缺少对应权益的金额凭证"
    return ""


def retrieve(request):
    query = request["query"].strip()
    if not query or len(query) > 4096:
        raise ValueError("查询长度应为 1 到 4096 字符")
    limit = max(1, min(50, int(request.get("top_k") or 8)))
    docs = catalog(request)
    trace = {"mode": "hybrid", "eligible": len(docs), "reason": ""}
    chunks = {}
    for key, d in docs.items():
        for index, chunk in enumerate(knowledge.chunk_text(d["content"], d["path"])):
            chunks[key + (index,)] = {k: v for k, v in d.items() if k not in ("sha", "content")}
            chunks[key + (index,)].update(
                chunk_index=index, text=knowledge._strip_ctx(chunk), cosine=0, score=0.0
            )
    for rank, hit in enumerate(lexical_rank(query, list(chunks.values())), 1):
        hit["score"] = 1 / (60 + rank)
    try:
        dense = (
            knowledge.dense_search(request["space_id"], list({key[0] for key in docs}), query, 50)
            if docs
            else []
        )
    except Exception:
        dense = []
        trace["mode"] = "lexical"
    for rank, row in enumerate(dense, 1):
        hit = chunks.get((row["store_id"], row["doc_id"], row["chunk_index"]))
        if hit and row["text"] == hit["text"]:
            hit["cosine"] = row["score"]
            hit["score"] += 2 / (60 + rank)
    matches = sorted(
        (h for h in chunks.values() if h["score"] or h["exact"]),
        key=lambda h: (h["exact"], h["score"]),
        reverse=True,
    )
    trace["reason"] = unsupported(query, matches)
    if trace["reason"]:
        return {"trace": trace, "results": []}
    first = matches[0]
    if first.get("case") and all(h.get("case") == first["case"] for h in matches):
        matches.sort(key=lambda h: h.get("valid_from", ""))
    elif first.get("case"):
        group = [
            h
            for h in chunks.values()
            if h.get("case") == first["case"] and h["store_id"] == first["store_id"] and h is not first
        ]
        matches = [first] + group + [h for h in matches[1:] if h not in group]
    output = []
    for h in matches[:limit]:
        h["reason"] = (
            "精确标识"
            if h["exact"]
            else "同一工单"
            if h.get("case") and h["case"] == first.get("case")
            else "语义与关键词"
            if h["cosine"] and h["lexical"]
            else "关键词"
            if h["lexical"]
            else "语义"
        )
        h["score"] = round(h["score"], 6)
        output.append(h)
    return {"results": output, "trace": trace}
