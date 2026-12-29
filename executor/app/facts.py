"""Server-side binding for the private data-platform gateway."""

import json
from pathlib import Path

import httpx

from . import config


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
    elif operation != "work":
        raise ValueError("不支持此操作")
    remote = site["remote"]
    transport = httpx.AsyncHTTPTransport(uds=str(root / "facts.sock")) if remote else None
    base = "http://localhost" if remote else "http://meridian-facts:8000"
    try:
        async with httpx.AsyncClient(timeout=13, transport=transport, trust_env=False) as client:
            response = await client.post(
                base + "/" + operation, json=body, headers={"Authorization": "Bearer " + site["token"]}
            )
            if response.status_code == 409:
                raise ValueError(response.json()["detail"])
            if response.status_code == 422:
                raise ValueError("请检查工单字段和回放时间，时间须带时区")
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
