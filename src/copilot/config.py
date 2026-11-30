"""Settings, read from environment variables (and a local .env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    embed_provider: str
    embed_model: str
    llm_provider: str
    llm_model: str
    ollama_host: str

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def duckdb_path(self) -> Path:
        return self.data_dir / "security.duckdb"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"


def get_settings() -> Settings:
    return Settings(
        data_dir=Path(os.getenv("DATA_DIR", "data")),
        embed_provider=os.getenv("EMBED_PROVIDER", "sentence-transformers"),
        embed_model=os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5"),
        llm_provider=os.getenv("LLM_PROVIDER", "ollama"),
        llm_model=os.getenv("LLM_MODEL", "llama3.1:8b"),
        ollama_host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
    )
