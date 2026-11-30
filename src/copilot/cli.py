"""Command line entry point: ``copilot --help``."""

from __future__ import annotations

from pathlib import Path

import typer

from copilot.config import get_settings
from copilot.embeddings import get_embedder
from copilot.ingest import kev as kev_ingest
from copilot.ingest import nist as nist_ingest
from copilot.rag.answer import ask as rag_ask
from copilot.rag.store import ControlStore
from copilot.sql.schema_docs import DEFAULT_MANIFEST, schema_prompt

app = typer.Typer(help="Security data copilot", no_args_is_help=True)
ingest_app = typer.Typer(help="Download and load the public datasets", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")


def _store() -> ControlStore:
    settings = get_settings()
    return ControlStore(settings.chroma_dir, get_embedder(settings))


@ingest_app.command("nist")
def ingest_nist() -> None:
    """Download NIST SP 800-53 Rev. 5, chunk it by control, and embed it."""
    settings = get_settings()
    path = nist_ingest.download_catalog(settings.raw_dir / "nist_800_53_rev5.json")
    chunks = nist_ingest.parse_catalog(path)
    typer.echo(f"Parsed {len(chunks)} chunks. Embedding with {settings.embed_provider}...")
    count = _store().rebuild(chunks)
    typer.echo(f"Indexed {count} chunks into {settings.chroma_dir}")


@ingest_app.command("kev")
def ingest_kev(assets: int = typer.Option(200, help="Number of synthetic assets")) -> None:
    """Load the CISA KEV catalog and a synthetic asset inventory into DuckDB."""
    settings = get_settings()
    path = kev_ingest.download_kev(settings.raw_dir / "kev.json")
    counts = kev_ingest.load(settings.duckdb_path, path, n_assets=assets)
    for table, n in counts.items():
        typer.echo(f"{table:15s} {n:>6} rows")
    typer.echo(f"Database: {settings.duckdb_path}")


@app.command()
def search(
    query: str,
    k: int = typer.Option(5, help="Number of passages to return"),
    family: str | None = typer.Option(None, help='Filter by family, e.g. "Access Control"'),
) -> None:
    """Retrieval only: show the passages that would be handed to the LLM."""
    for hit in _store().search(query, k=k, family=family):
        typer.echo(f"{hit.score:.3f}  {hit.control_id:10s} {hit.title}  [{hit.part}]")


@app.command()
def ask(question: str, k: int = typer.Option(5, help="Passages to retrieve")) -> None:
    """Full RAG: retrieve passages, then generate a cited answer."""
    answer = rag_ask(get_settings(), _store(), question, k=k)
    typer.echo(answer.text)
    if answer.sources:
        typer.echo("\nSources:")
        for hit in answer.sources:
            typer.echo(f"  {hit.control_id:10s} {hit.title}")


MANIFEST_OPTION = typer.Option(DEFAULT_MANIFEST, help="dbt manifest file")


@app.command("schema-docs")
def schema_docs(manifest: Path = MANIFEST_OPTION) -> None:
    """Print the table and column docs from dbt that the SQL agent will be given."""
    typer.echo(schema_prompt(manifest))


if __name__ == "__main__":
    app()
