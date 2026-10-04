"""Helpers for sending JSON schemas to structured-output APIs.

Hosted structured-output features accept a conservative JSON Schema subset. Our
Pydantic schemas use `$ref`/`$defs` and length/range constraints, so they are
normalised here: refs inlined, unsupported keywords dropped, every object closed
(`additionalProperties: false`) with all properties required. The response is
still validated against the full Pydantic model afterwards, so no constraint is lost.
"""

from __future__ import annotations

import copy
from typing import Any

_DROP = {
    "title",
    "description",
    "default",
    "examples",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minItems",
    "maxItems",
    "pattern",
    "format",
}


def to_strict_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    defs = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, list):
            return [resolve(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            name = node["$ref"].split("/")[-1]
            return resolve(copy.deepcopy(defs[name]))
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in _DROP or key == "$defs":
                continue
            out[key] = resolve(value)
        if out.get("type") == "object" and "properties" in out:
            out["additionalProperties"] = False
            out["required"] = list(out["properties"].keys())
        return out

    result: dict[str, Any] = resolve(schema)
    return result
