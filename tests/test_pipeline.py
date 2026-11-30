"""Offline tests: tiny fixtures and the hash embedder, so no network or model is needed."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from copilot.embeddings import HashEmbedder
from copilot.ingest import kev, nist
from copilot.rag.answer import build_prompt
from copilot.rag.store import ControlStore
from copilot.sql.schema_docs import load_table_docs, schema_prompt

MINI_CATALOG = {
    "catalog": {
        "groups": [
            {
                "id": "ac",
                "title": "Access Control",
                "controls": [
                    {
                        "id": "ac-2",
                        "title": "Account Management",
                        "params": [
                            {
                                "id": "ac-02_odp.01",
                                "props": [{"name": "alt-identifier", "value": "ac-2_prm_1"}],
                                "label": "frequency",
                            },
                            {"id": "ac-02_odp.02", "select": {"choice": ["disable", "remove"]}},
                        ],
                        "props": [
                            {"name": "label", "value": "AC-02", "class": "zero-padded"},
                            {"name": "label", "value": "AC-2"},
                        ],
                        "parts": [
                            {
                                "name": "statement",
                                "parts": [
                                    {
                                        "name": "item",
                                        "props": [{"name": "label", "value": "a."}],
                                        "prose": "Review accounts {{ insert: param, ac-2_prm_1 }};",
                                    },
                                    {
                                        "name": "item",
                                        "props": [{"name": "label", "value": "b."}],
                                        "prose": "{{ insert: param, ac-02_odp.02 }} stale accounts.",
                                    },
                                ],
                            },
                            {"name": "guidance", "prose": "Account types include individual."},
                        ],
                        "controls": [
                            {
                                "id": "ac-2.1",
                                "title": "Automated System Account Management",
                                "props": [{"name": "label", "value": "AC-2(1)"}],
                                "parts": [
                                    {
                                        "name": "statement",
                                        "prose": "Support account management using automation.",
                                    }
                                ],
                            },
                            {
                                "id": "ac-2.10",
                                "title": "Shared Credential Change",
                                "props": [
                                    {"name": "label", "value": "AC-2(10)"},
                                    {"name": "status", "value": "withdrawn"},
                                ],
                            },
                        ],
                    }
                ],
            },
            {
                "id": "cp",
                "title": "Contingency Planning",
                "controls": [
                    {
                        "id": "cp-9",
                        "title": "System Backup",
                        "props": [{"name": "label", "value": "CP-9"}],
                        "parts": [
                            {
                                "name": "statement",
                                "prose": "Conduct backups of user-level information.",
                            }
                        ],
                    }
                ],
            },
        ]
    }
}

MINI_KEV = {
    "vulnerabilities": [
        {
            "cveID": "CVE-2099-0001",
            "vendorProject": "ExampleCorp",
            "product": "Gateway",
            "vulnerabilityName": "ExampleCorp Gateway RCE",
            "dateAdded": "2025-01-10",
            "shortDescription": "Remote code execution.",
            "requiredAction": "Apply updates.",
            "dueDate": "2025-01-31",
            "knownRansomwareCampaignUse": "Known",
            "cwes": ["CWE-78"],
            "notes": "",
        },
        {
            # Minimal record: optional fields missing.
            "cveID": "CVE-2099-0002",
            "vendorProject": "OtherCo",
            "product": "Mail",
            "dateAdded": "2025-02-01",
            "dueDate": "2025-02-22",
        },
    ]
}


@pytest.fixture
def chunks(tmp_path: Path) -> list[nist.Chunk]:
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(MINI_CATALOG))
    return nist.parse_catalog(path)


def test_parse_ids_and_withdrawn(chunks):
    assert [c.control_id for c in chunks] == ["AC-2", "AC-2(1)", "CP-9"]
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_params_are_resolved(chunks):
    text = chunks[0].text
    assert "{{" not in text
    assert "[Assignment: frequency]" in text
    assert "[Selection: disable; remove]" in text
    assert text.startswith("AC-2 Account Management (family: Access Control)")
    assert "Guidance: Account types include individual." in text


def test_long_controls_split(tmp_path, monkeypatch):
    monkeypatch.setattr(nist, "MAX_CHUNK_CHARS", 80)
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(MINI_CATALOG))
    ac2 = [c for c in nist.parse_catalog(path) if c.control_id == "AC-2"]
    assert [c.part for c in ac2] == ["statement", "guidance"]
    assert all(c.text.startswith("AC-2 Account Management") for c in ac2)


def test_store_roundtrip_and_filter(tmp_path, chunks):
    store = ControlStore(tmp_path / "chroma", HashEmbedder())
    assert store.rebuild(chunks) == 3
    assert store.rebuild(chunks) == 3  # idempotent

    hits = store.search("backups of user information", k=2)
    assert hits[0].control_id == "CP-9"
    assert hits[0].score > hits[1].score

    filtered = store.search("backups", k=3, family="Access Control")
    assert {h.family for h in filtered} == {"Access Control"}

    prompt = build_prompt("What about backups?", hits)
    assert "[1] CP-9 System Backup" in prompt and prompt.endswith("What about backups?")


def test_embedder_mismatch_is_detected(tmp_path, chunks):
    ControlStore(tmp_path / "chroma", HashEmbedder()).rebuild(chunks)

    class Other(HashEmbedder):
        name = "other"

    with pytest.raises(RuntimeError, match="Re-run"):
        ControlStore(tmp_path / "chroma", Other()).search("anything")


def test_kev_load(tmp_path):
    src = tmp_path / "kev.json"
    src.write_text(json.dumps(MINI_KEV))
    db = tmp_path / "sec.duckdb"

    counts = kev.load(db, src, n_assets=20, seed=1)
    assert counts["kev"] == 2 and counts["assets"] == 20 and counts["asset_software"] >= 40

    con = duckdb.connect(str(db), read_only=True)
    try:
        row = con.execute(
            "SELECT due_date - date_added, cwes FROM kev WHERE cve_id = 'CVE-2099-0001'"
        ).fetchone()
        assert row == (21, ["CWE-78"])
        joined = con.execute(
            "SELECT count(*) FROM asset_software s JOIN kev k USING (vendor, product)"
        ).fetchone()[0]
        assert joined > 0
        first = con.execute("SELECT * FROM assets ORDER BY asset_id").fetchall()
    finally:
        con.close()

    # Same seed, same data.
    kev.load(db, src, n_assets=20, seed=1)
    con = duckdb.connect(str(db), read_only=True)
    try:
        assert con.execute("SELECT * FROM assets ORDER BY asset_id").fetchall() == first
    finally:
        con.close()


def test_schema_docs_from_dbt_manifest(tmp_path):
    manifest = {
        "nodes": {
            "model.p.fct": {
                "resource_type": "model", "schema": "marts", "name": "fct_asset_exposure",
                "description": "One row per asset\n  and KEV entry.",
                "columns": {"asset_id": {"description": "Exposed asset."}, "cve_id": {"description": ""}},
            },
            "model.p.stg": {"resource_type": "model", "schema": "staging", "name": "stg_kev",
                            "description": "Staging.", "columns": {}},
            "test.p.t": {"resource_type": "test", "schema": "marts", "name": "unique_x"},
        }
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))

    docs = load_table_docs(path)
    assert [d.name for d in docs] == ["marts.fct_asset_exposure"]  # staging and tests excluded
    text = schema_prompt(path)
    assert text.startswith("Table marts.fct_asset_exposure: One row per asset and KEV entry.")
    assert "  - asset_id: Exposed asset." in text and "  - cve_id" in text

    with pytest.raises(FileNotFoundError, match="dbt build"):
        load_table_docs(tmp_path / "missing.json")
