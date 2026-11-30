"""Turn the dbt project's documentation into schema context for text-to-SQL.

dbt writes ``target/manifest.json`` on every run. It holds each model's
description, schema and column descriptions. Feeding that to the SQL-writing
model means the data dictionary has one source of truth: the dbt YAML files.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MANIFEST = Path("transform/target/manifest.json")


@dataclass(frozen=True)
class TableDoc:
    name: str  # schema-qualified, e.g. "marts.fct_asset_exposure"
    description: str
    columns: list[tuple[str, str]]  # (column name, description)

    def to_text(self) -> str:
        lines = [f"Table {self.name}: {self.description}".rstrip(": ")]
        lines += [f"  - {col}: {desc}" if desc else f"  - {col}" for col, desc in self.columns]
        return "\n".join(lines)


def load_table_docs(manifest_path: Path = DEFAULT_MANIFEST, schemas: tuple[str, ...] = ("marts",)) -> list[TableDoc]:
    """Read documented models from a dbt manifest, limited to the given schemas.

    Only the marts are exposed by default: they are the tables built for
    answering questions, so the SQL model is not tempted by raw or staging data.
    """
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"{manifest_path} not found. Run `dbt build` inside transform/ first."
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    docs: list[TableDoc] = []
    for node in manifest["nodes"].values():
        if node.get("resource_type") != "model" or node.get("schema") not in schemas:
            continue
        columns = [(name, " ".join(col.get("description", "").split()))
                   for name, col in node.get("columns", {}).items()]
        docs.append(TableDoc(
            name=f"{node['schema']}.{node['name']}",
            description=" ".join(node.get("description", "").split()),
            columns=columns,
        ))
    return sorted(docs, key=lambda d: d.name)


def schema_prompt(manifest_path: Path = DEFAULT_MANIFEST, schemas: tuple[str, ...] = ("marts",)) -> str:
    """All table docs as one block of text, ready to place in a prompt."""
    return "\n\n".join(doc.to_text() for doc in load_table_docs(manifest_path, schemas))
