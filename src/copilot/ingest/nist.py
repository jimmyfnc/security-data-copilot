"""Ingest NIST SP 800-53 Rev. 5 into the vector store.

Source: the official machine-readable OSCAL catalog published by NIST.

Chunking strategy
-----------------
The catalog is already structured, so we chunk on its natural boundaries
instead of blindly splitting every N characters:

* one chunk per control or control enhancement (e.g. ``AC-2``, ``AC-2(1)``)
* if a control is long, its *statement* (the requirement) and *guidance*
  (the discussion) become separate chunks
* every chunk starts with a header line (ID, title, family) so the embedding
  carries that context even when the body text does not repeat it
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

CATALOG_URL = (
    "https://raw.githubusercontent.com/usnistgov/oscal-content/main/"
    "nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_catalog.json"
)

MAX_CHUNK_CHARS = 1800
_INSERT = re.compile(r"\{\{\s*insert:\s*param,\s*([^\s}]+)\s*\}\}")


@dataclass(frozen=True)
class Chunk:
    chunk_id: str  # unique, e.g. "AC-2#statement"
    control_id: str  # e.g. "AC-2" or "AC-2(1)"
    title: str
    family: str
    part: str  # "full" | "statement" | "guidance"
    text: str

    @property
    def metadata(self) -> dict[str, str]:
        return {
            "control_id": self.control_id,
            "title": self.title,
            "family": self.family,
            "part": self.part,
            "source": "NIST SP 800-53 Rev. 5",
        }


def download_catalog(dest: Path, url: str = CATALOG_URL) -> Path:
    """Download the catalog once; later runs reuse the cached copy."""
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as resp:
        resp.raise_for_status()
        with dest.open("wb") as fh:
            for block in resp.iter_bytes():
                fh.write(block)
    return dest


def parse_catalog(path: Path) -> list[Chunk]:
    catalog = json.loads(path.read_text(encoding="utf-8"))["catalog"]
    chunks: list[Chunk] = []
    for group in catalog.get("groups", []):
        family = group["title"]
        for control in group.get("controls", []):
            chunks.extend(_control_chunks(control, family, inherited_params={}))
    return chunks


# --------------------------------------------------------------------------
# internals
# --------------------------------------------------------------------------


def _control_chunks(control: dict, family: str, inherited_params: dict) -> list[Chunk]:
    params = {**inherited_params, **_param_index(control.get("params", []))}
    out: list[Chunk] = []

    if not _is_withdrawn(control):
        control_id = _label(control)
        title = control["title"]
        header = f"{control_id} {title} (family: {family})"
        statement = _part_text(control, "statement", params)
        guidance = _part_text(control, "guidance", params)

        if statement or guidance:
            combined = "\n".join(
                s
                for s in (
                    header,
                    f"Statement: {statement}" if statement else "",
                    f"Guidance: {guidance}" if guidance else "",
                )
                if s
            )
            if len(combined) <= MAX_CHUNK_CHARS or not (statement and guidance):
                out.append(Chunk(f"{control_id}#full", control_id, title, family, "full", combined))
            else:
                out.append(
                    Chunk(
                        f"{control_id}#statement",
                        control_id,
                        title,
                        family,
                        "statement",
                        f"{header}\nStatement: {statement}",
                    )
                )
                out.append(
                    Chunk(
                        f"{control_id}#guidance",
                        control_id,
                        title,
                        family,
                        "guidance",
                        f"{header}\nGuidance: {guidance}",
                    )
                )

    # Enhancements are nested controls, e.g. AC-2(1) under AC-2.
    for child in control.get("controls", []):
        out.extend(_control_chunks(child, family, params))
    return out


def _is_withdrawn(control: dict) -> bool:
    return any(
        p.get("name") == "status" and p.get("value") == "withdrawn"
        for p in control.get("props", [])
    )


def _label(control: dict) -> str:
    """Human label such as ``AC-2`` or ``AC-2(1)``."""
    for prop in control.get("props", []):
        if prop.get("name") == "label" and "class" not in prop:
            return prop["value"]
    # Fallback: derive from the id ("ac-2.1" -> "AC-2(1)").
    base, _, enh = control["id"].upper().partition(".")
    return f"{base}({enh})" if enh else base


def _param_index(params: list[dict]) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for param in params:
        index[param["id"]] = param
        for prop in param.get("props", []):
            if prop.get("name") == "alt-identifier":
                index[prop["value"]] = param
    return index


def _resolve(prose: str, params: dict[str, dict], depth: int = 0) -> str:
    """Replace ``{{ insert: param, X }}`` placeholders with readable text."""

    def sub(match: re.Match) -> str:
        param = params.get(match.group(1))
        if param is None or depth > 3:
            return "[organization-defined value]"
        select = param.get("select")
        if select:
            choices = "; ".join(_resolve(c, params, depth + 1) for c in select.get("choice", []))
            return f"[Selection: {choices}]"
        return f"[Assignment: {param.get('label', 'organization-defined value')}]"

    return _INSERT.sub(sub, prose)


def _part_text(control: dict, name: str, params: dict[str, dict]) -> str:
    for part in control.get("parts", []):
        if part.get("name") == name:
            return " ".join(_flatten(part, params)).strip()
    return ""


def _flatten(part: dict, params: dict[str, dict]) -> list[str]:
    pieces: list[str] = []
    label = next((p["value"] for p in part.get("props", []) if p.get("name") == "label"), "")
    prose = part.get("prose", "")
    if prose:
        text = _resolve(prose, params)
        pieces.append(f"{label} {text}".strip())
    for child in part.get("parts", []):
        pieces.extend(_flatten(child, params))
    return pieces
