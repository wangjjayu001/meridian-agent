"""Server-side binding for the private data-platform gateway."""

import json
import re
from pathlib import Path

import httpx

from . import config


def verifier(payload):
    # Names can be copied. Only server-provisioned IDs opt into a verification adapter.
    from .commerce import CommerceVerifier

    path = config.DATA_DIR / "providers" / "facts.json"
    if not path.is_file():
        return None
    site = json.loads(path.read_text("utf8"))
    if site.get("space") != payload.get("space_id"):
        return None
    ident = payload.get("agent", {}).get("id")
    return next(
        (CommerceVerifier(role) for role, agent in site["agents"].items() if ident and agent == ident), None
    )


async def panel(body):
    root = config.DATA_DIR / "providers"
    try:
        binding = json.loads((root / "panels.json").read_text("utf8"))[body["space"]][body["agent"]]
        provider = binding["provider"]
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", provider):
            raise ValueError("交互服务标识无效")
        site = json.loads((root / (provider + ".json")).read_text("utf8"))
        if (
            not body.get("principal")
            or not body.get("session")
            or body["version"] != binding["version"]
            or site["space"] != body["space"]
            or site["agents"].get(binding["role"]) != body["agent"]
            or binding.get("store") != site.get("store")
            or (body["action"] != "get" and not body.get("canAct"))
        ):
            raise ValueError("当前会话未获操作授权")
        data = {k: body[k] for k in ("principal", "session", "item", "revision", "action", "values")}
        data["panel"] = binding["panel"]
    except (KeyError, OSError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("该会话没有可用的交互服务") from exc
    result = await send(site, provider, "panel", data)
    if not body.get("canAct"):
        result["actions"] = []
    return result


async def fetch(space, operation, body, binding=None):
    root = config.DATA_DIR / "providers"
    path = root / "facts.json"
    if not path.is_file():
        raise ValueError("当前空间未配置数据平台连接")
    site = json.loads(path.read_text("utf8"))
    if site["space"] != space or not body.get("principal"):
        raise ValueError("无权访问该数据源")
    if operation == "recall":
        if binding != (site["store"], site["agents"].get(body["role"])) or not binding[1]:
            raise ValueError("智能体与数据源未绑定")
    else:
        raise ValueError("不支持此操作")
    return await send(site, "facts", operation, body)


async def send(site, provider, operation, body):
    root = config.DATA_DIR / "providers"
    remote = site["remote"]
    transport = httpx.AsyncHTTPTransport(uds=str(root / (provider + ".sock"))) if remote else None
    base = "http://localhost" if remote else f"http://meridian-{provider}:8000"
    try:
        async with httpx.AsyncClient(timeout=13, transport=transport, trust_env=False) as client:
            response = await client.post(
                base + "/" + operation, json=body, headers={"Authorization": "Bearer " + site["token"]}
            )
            if response.status_code == 409:
                raise ValueError(response.json()["detail"])
            if response.status_code == 422:
                raise ValueError("请检查输入字段和时间格式")
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as exc:
        raise ValueError("本地数据平台不可用，未使用离线副本。请恢复连接后重试") from exc


async def snapshot(payload, role, request):
    stores = payload["memory_stores"]
    if len(stores) != 1 or stores[0].get("access") != "ro":
        raise ValueError("业务核验需要单个只读知识库")
    fields = {k: request.get(k) for k in ("query", "as_of", "known_at", "excluded")}
    return await fetch(
        payload["space_id"],
        "recall",
        dict(principal=payload["user_id"], role=role, **fields),
        (stores[0]["id"], payload["agent"]["id"]),
    )


def candidates(documents, allowed):
    return [d for d in documents if Path(d["path"]).stem in allowed]
