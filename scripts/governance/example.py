"""Write an entirely synthetic offline fixture. No network or platform changes."""

import argparse
import hashlib
import json
from pathlib import Path
from uuid import UUID


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)


def generate(destination, space, store):
    destination.mkdir(parents=True, exist_ok=False)
    docs = destination / "cards"
    docs.mkdir()
    events, decisions = [], []
    for index, text in enumerate(["容量不一致，暂停核价。", "本单运营确认关联正确，可进入核价。"], 1):
        key = f"example-{index}"
        content = f"DEMO-01 合成示例。{text}\n".encode()
        (docs / f"{key}.md").write_bytes(content)
        events.append(
            dict(
                id=key,
                sha256=hashlib.sha256(content).hexdigest(),
                case="DEMO-01",
                valid_from=f"2025-01-0{index}T00:00:00Z",
                recorded_at=f"2025-01-0{index}T06:00:00Z",
                requires=[events[-1]["id"]] if events else [],
            )
        )
        decisions.append(dict(ref=key, decision=text))

    folder = destination / "governance" / str(space) / str(store)
    write(folder.with_suffix(".json"), dict(version=1, validation=True, events=events))
    controls = [
        dict(id="A", input=dict(price_issue=True, conflict=True), expected="属性复核"),
        dict(id="B", input=dict(price_issue=True, conflict=True), expected="进入核价"),
    ]
    write(folder / "cases.json", dict(cases=[dict(id="DEMO-01", events=decisions)], controls=controls))
    period = "2025-01"
    data = dict(
        source="SYNTHETIC ONLY / generated example, including mock Olist schema",
        range_cn=["2025-01-01", "2025-01-31"],
        range_br=["2025-01-01", "2025-01-31"],
        lines=[
            dict(
                period=period,
                sku_id=1,
                store_id=1,
                units=2,
                paid="90.00",
                refunds="3.00",
                net="87.00",
                discount="10.00",
            )
        ],
        cost=[
            dict(period=period, funder="platform", discount="7.00"),
            dict(period=period, funder="seller", discount="3.00"),
        ],
        delivery=[dict(period=period, orders=4, comparable=3, late=1, undelivered=1)],
        refund=[dict(period=period, events=1, amount="3.00")],
    )
    data["sql_sha256"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    write(folder / "commerce.json", data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("space", type=UUID)
    parser.add_argument("store", type=UUID)
    args = parser.parse_args()
    generate(args.destination, args.space, args.store)
