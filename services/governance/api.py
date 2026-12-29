"""Private data-platform endpoint. One tenant per bearer token, no SQL endpoint."""

import json
import secrets
from pathlib import Path
from typing import Literal

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from panels import channel_card, product_card
from psycopg.rows import dict_row
from pydantic import AwareDatetime, BaseModel, Field
from queries import concepts, plan, work

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
settings = json.loads(Path("/run/facts.json").read_text())


def authorize(authorization: str = Header(default="")):
    for site in settings["sites"]:
        if secrets.compare_digest(authorization.encode(), ("Bearer " + site["token"]).encode()):
            return site["tenant"]
    raise HTTPException(403, "无权查询")


class Request(BaseModel):
    principal: int = Field(gt=0)


class Review(Request):
    session: str | None = None
    code: str = Field(max_length=48)
    action: str = "get"
    seq: int = Field(default=0, ge=0)
    reason: str = Field(default="", max_length=48)
    detail: str = Field(default="", max_length=240)


class Recall(Request):
    role: Literal["price", "channel", "store", "cost", "product", "fulfillment"]
    query: str = Field(min_length=1, max_length=3500)
    as_of: AwareDatetime | None = None
    known_at: AwareDatetime | None = None
    excluded: list[str] | None = Field(default=None, max_length=30)


def connect():
    return psycopg.connect(**settings["database"], connect_timeout=4, row_factory=dict_row)


class PanelRequest(Request):
    session: str = Field(min_length=1, max_length=100)
    panel: Literal["review", "recurrence"]
    item: str = Field(default="", max_length=80)
    action: str
    revision: int = Field(ge=0)
    values: dict[str, str]


@app.post("/panel")
def panel(req: PanelRequest, tenant: str = Depends(authorize)):
    try:
        with connect() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            if req.panel == "recurrence":
                db.execute("SET TRANSACTION READ ONLY")
                return product_card(db, req)
            if not req.item and req.action != "get":
                raise ValueError("请先选择记录")
            if set(req.values) - {"reason", "detail"}:
                raise ValueError("输入字段无效")
            code = req.item
            if not code:
                first = db.execute(
                    "SELECT code FROM ticket ORDER BY kind='price' DESC,code LIMIT 1"
                ).fetchone()
                if not first:
                    raise ValueError("暂无工单")
                code = first["code"]
            event = Review(
                principal=req.principal,
                session=req.session,
                code=code,
                action=req.action,
                seq=req.revision,
                **req.values,
            )
            return channel_card(work(db, tenant, event))
    except ValueError as exc:
        if isinstance(exc, ValueError) and hasattr(exc, "errors"):
            raise HTTPException(422, "字段格式不正确") from exc
        raise HTTPException(409, str(exc)) from exc
    except (psycopg.errors.UniqueViolation, psycopg.errors.SerializationFailure) as exc:
        raise HTTPException(409, "工单有新复核记录，请刷新") from exc


@app.post("/recall")
def recall(req: Recall, tenant: str = Depends(authorize)):
    req.excluded = req.excluded or []
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        try:
            facts = plan(db, tenant, req)
            allowed = concepts(db, req.role, req.query)
            return dict(allowed=allowed, **facts)
        except ValueError as exc:
            return dict(result=dict(status=str(exc)), allowed={})
