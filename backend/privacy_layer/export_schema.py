"""Print the JSON Schema of every type the UI sends or receives.

The frontend generates its TypeScript types from this output
(`npm run gen:types` in frontend/), so wire types are never written twice.
Run with: python -m privacy_layer.export_schema
"""

from __future__ import annotations

import json
from typing import Union

from pydantic import TypeAdapter

from privacy_layer.core.types import (
    AppSettings,
    ChatRequest,
    ConversationCreated,
    ConversationSummary,
    ConversationView,
    Event,
    InferenceReport,
    MaskPreview,
    PreviewRequest,
)

# One union so every wire type lands in a single schema's $defs.
WireTypes = Union[
    AppSettings,
    ChatRequest,
    ConversationCreated,
    ConversationSummary,
    ConversationView,
    Event,
    InferenceReport,
    PreviewRequest,
    MaskPreview,
]


def _drop_field_titles(node: object) -> None:
    # Pydantic titles every field; codegen would turn each into a type alias.
    if isinstance(node, dict):
        for prop in node.get("properties", {}).values():
            prop.pop("title", None)
        for value in node.values():
            _drop_field_titles(value)
    elif isinstance(node, list):
        for item in node:
            _drop_field_titles(item)


def wire_schema() -> dict[str, object]:
    schema = TypeAdapter(WireTypes).json_schema(mode="serialization")
    _drop_field_titles(schema)
    schema["title"] = "WireTypes"
    return schema


if __name__ == "__main__":
    print(json.dumps(wire_schema(), indent=2))
