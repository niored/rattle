"""JSON Schemas for the shared contracts, generated from the dataclasses.

Run ``python -m archie_rules.schema`` to rewrite ``schemas/*.schema.json``; a
test checks the committed files match.
"""

from __future__ import annotations

import collections.abc
import dataclasses
import json
import sys
import typing
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from pathlib import Path

from . import contracts

PUBLISHED = ("Signal", "Proposal", "Order")


def _type_schema(tp, defs: dict) -> dict:
    origin = typing.get_origin(tp)
    args = typing.get_args(tp)
    if origin is typing.Union:
        options = [a for a in args if a is not type(None)]
        inner = _type_schema(options[0], defs)
        return {"anyOf": [inner, {"type": "null"}]}
    if origin in (tuple,):
        item = args[0] if args else typing.Any
        return {"type": "array", "items": _type_schema(item, defs)}
    if origin in (collections.abc.Mapping, dict):
        return {"type": "object"}
    if isinstance(tp, type) and issubclass(tp, Enum):
        return {"type": "string", "enum": [m.value for m in tp]}
    if tp is Decimal:
        return {"type": "string", "pattern": r"^-?\d+(\.\d+)?$"}
    if tp is datetime:
        return {"type": "string", "format": "date-time"}
    if tp is date:
        return {"type": "string", "format": "date"}
    if tp is time:
        return {"type": "string", "pattern": r"^\d{2}:\d{2}$"}
    if tp is str:
        return {"type": "string"}
    if tp is bool:
        return {"type": "boolean"}
    if tp is int:
        return {"type": "integer"}
    if dataclasses.is_dataclass(tp):
        name = tp.__name__
        if name not in defs:
            defs[name] = {}
            defs[name] = _object_schema(tp, defs)
        return {"$ref": f"#/$defs/{name}"}
    return {}


def _object_schema(cls, defs: dict) -> dict:
    hints = typing.get_type_hints(cls)
    props = {f.name: _type_schema(hints[f.name], defs) for f in dataclasses.fields(cls)}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [f.name for f in dataclasses.fields(cls)],
        "properties": props,
    }


def schema_for(name: str) -> dict:
    cls = getattr(contracts, name)
    defs: dict = {}
    body = _object_schema(cls, defs)
    out = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://archie.local/schemas/{name.lower()}.schema.json",
        "title": name,
        **body,
    }
    if defs:
        out["$defs"] = {k: defs[k] for k in sorted(defs)}
    return out


def render(name: str) -> str:
    return json.dumps(schema_for(name), indent=2, sort_keys=False) + "\n"


SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


def main() -> int:
    SCHEMA_DIR.mkdir(exist_ok=True)
    for name in PUBLISHED:
        (SCHEMA_DIR / f"{name.lower()}.schema.json").write_text(render(name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
