"""Load the CISA Known Exploited Vulnerabilities (KEV) catalog into DuckDB,
plus a synthetic asset inventory to join against.

Tables
------
kev             one row per actively exploited CVE (real, public data)
assets          synthetic hosts (seeded, so everyone gets the same data)
asset_software  synthetic software installed on each host; vendor/product
                pairs are drawn from KEV plus some clean decoys, so questions
                like "which internet-facing assets run software with an
                overdue KEV entry?" have non-trivial answers
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

import duckdb
import httpx

KEV_URLS = (
    "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
    # Official CISA mirror on GitHub, used if cisa.gov is unreachable.
    "https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json",
)

SCHEMA = """
CREATE OR REPLACE TABLE kev (
    cve_id            VARCHAR PRIMARY KEY,
    vendor            VARCHAR,
    product           VARCHAR,
    vulnerability_name VARCHAR,
    date_added        DATE,
    description       VARCHAR,
    required_action   VARCHAR,
    due_date          DATE,
    ransomware_use    VARCHAR,   -- 'Known' | 'Unknown'
    cwes              VARCHAR[],
    notes             VARCHAR
);
CREATE OR REPLACE TABLE assets (
    asset_id        INTEGER PRIMARY KEY,
    hostname        VARCHAR,
    business_unit   VARCHAR,
    environment     VARCHAR,   -- 'prod' | 'staging' | 'dev'
    criticality     VARCHAR,   -- 'low' | 'medium' | 'high' | 'critical'
    internet_facing BOOLEAN,
    owner_team      VARCHAR
);
CREATE OR REPLACE TABLE asset_software (
    asset_id     INTEGER,
    vendor       VARCHAR,
    product      VARCHAR,
    version      VARCHAR,
    last_patched DATE
);
"""

_DECOYS = [
    ("Acme Systems", "Ledger Server"),
    ("Northwind", "Inventory Agent"),
    ("Globex", "Print Spooler Pro"),
    ("Initech", "TPS Reporter"),
    ("Umbra Labs", "Queue Broker"),
]
_UNITS = ["Finance", "Engineering", "Sales", "HR", "Operations", "Customer Support"]
_TEAMS = ["platform", "netops", "appsec", "it-helpdesk", "data-eng", "sre"]
_ROLES = ["web", "db", "app", "vpn", "mail", "file", "ci", "edge"]


def download_kev(dest: Path) -> Path:
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for url in KEV_URLS:
        try:
            resp = httpx.get(url, follow_redirects=True, timeout=60)
            resp.raise_for_status()
            dest.write_bytes(resp.content)
            return dest
        except httpx.HTTPError as exc:  # try the mirror
            last_error = exc
    raise RuntimeError(f"Could not download the KEV catalog: {last_error}")


def load(db_path: Path, kev_json: Path, n_assets: int = 200, seed: int = 42) -> dict[str, int]:
    """(Re)build all three tables. Returns row counts."""
    vulns = json.loads(kev_json.read_text(encoding="utf-8"))["vulnerabilities"]
    db_path.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(db_path))
    try:
        con.execute(SCHEMA)
        con.executemany(
            "INSERT INTO kev VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    v["cveID"],
                    v.get("vendorProject"),
                    v.get("product"),
                    v.get("vulnerabilityName"),
                    v.get("dateAdded"),
                    v.get("shortDescription"),
                    v.get("requiredAction"),
                    v.get("dueDate"),
                    v.get("knownRansomwareCampaignUse"),
                    v.get("cwes") or [],
                    v.get("notes"),
                )
                for v in vulns
            ],
        )

        assets, software = _synthesize(vulns, n_assets, seed)
        con.executemany("INSERT INTO assets VALUES (?, ?, ?, ?, ?, ?, ?)", assets)
        con.executemany("INSERT INTO asset_software VALUES (?, ?, ?, ?, ?)", software)

        return {
            t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("kev", "assets", "asset_software")
        }
    finally:
        con.close()


def _synthesize(vulns: list[dict], n_assets: int, seed: int) -> tuple[list[tuple], list[tuple]]:
    rng = random.Random(seed)
    # Sorted so the output is identical for the same KEV file and seed.
    kev_products = sorted({(v.get("vendorProject") or "", v.get("product") or "") for v in vulns})
    catalog = kev_products + _DECOYS
    today = date(2026, 1, 1)  # fixed anchor keeps the dataset reproducible

    assets: list[tuple] = []
    software: list[tuple] = []
    for asset_id in range(1, n_assets + 1):
        role = rng.choice(_ROLES)
        env = rng.choices(["prod", "staging", "dev"], weights=[5, 2, 3])[0]
        assets.append(
            (
                asset_id,
                f"{role}-{env}-{asset_id:03d}",
                rng.choice(_UNITS),
                env,
                rng.choices(["low", "medium", "high", "critical"], weights=[3, 4, 2, 1])[0],
                role in {"web", "vpn", "mail", "edge"} and rng.random() < 0.7,
                rng.choice(_TEAMS),
            )
        )
        for vendor, product in rng.sample(catalog, k=rng.randint(2, 6)):
            version = f"{rng.randint(1, 12)}.{rng.randint(0, 9)}.{rng.randint(0, 20)}"
            patched = today - timedelta(days=rng.randint(0, 720))
            software.append((asset_id, vendor, product, version, patched))
    return assets, software
