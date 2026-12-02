# Security Data Copilot

Ask security and compliance questions in plain English and get answers grounded in
public data: **NIST SP 800-53 Rev. 5** controls (retrieved with RAG) and the
**CISA Known Exploited Vulnerabilities** catalog joined to an asset inventory (queried with SQL).

> "Which internet-facing prod assets run software with a KEV entry tied to ransomware,
> and which NIST controls cover patching it?"

This repo is built in stages. Each stage adds one idea and is measured before moving on.

| Stage | What it adds | Status |
|---|---|---|
| 1 | Plain RAG over NIST 800-53: chunk, embed, retrieve, answer with citations, retrieval eval | **Done** |
| 2a | dbt transformation layer: staging and mart models, tests, docs that feed the SQL agent | **Done** |
| 2b | Text-to-SQL tool over the dbt marts with a self-correction loop ([#3](../../issues/3)) | Next |
| 3 | LangGraph agent: structured-output router (docs / SQL / both), retries, checkpointing, human approval before SQL runs ([#4](../../issues/4)) | Planned |
| 3b | MCP server exposing the copilot's tools to any MCP host ([#7](../../issues/7)) | Planned |
| 3c | KEV triage agent on the Claude Agent SDK, with least-privilege tools and hooks ([#8](../../issues/8)) | Planned |
| 3d | Write actions with preview, confirm and undo, governed by a written tool policy ([#12](../../issues/12)) | Planned |
| 4 | Model comparison, cost tracking and usage analytics ([#9](../../issues/9)); prompt-injection tests, access control and audit log ([#10](../../issues/10)) | Planned |
| 5 | Tracing, answer evals in CI, reranker, semantic layer, API and deploy ([#6](../../issues/6)) | Planned |
| 6 | Numbers people can check: one definition per figure, sources on every number, change explanations ([#11](../../issues/11)); targeted insights, messy-data import and a feedback loop ([#13](../../issues/13)) | Planned |
| Data | dbt packages, snapshot, freshness, contracts ([#1](../../issues/1)); Airflow 3 with Cosmos ([#2](../../issues/2)); Snowflake and slim CI ([#5](../../issues/5)) | Planned |

## Learn with this repo

The repo doubles as a course. [`guide/`](guide/) holds a 20-module study guide that follows
the stages above: the idea, exercises in this code, a quiz and open questions for each topic.

1. Fork the repo on GitHub, then clone your fork. Your commits go to your fork.
2. Follow the [Quickstart](#quickstart) to set up Python and the data.
3. Open the guide: double-click `guide/open.cmd` on Windows, or run `sh guide/open.sh` on
   macOS or Linux and open http://localhost:8765. Progress is saved in your browser only.
4. Work through the stages. The roadmap issues live on the
   [original repo](https://github.com/jimmyfnc/security-data-copilot/issues). Forks start
   with Issues turned off: turn them on under Settings if you want to track your own.

The guide can grade your written answers with a local [Ollama](https://ollama.com) model.
Add `?model=<name>` to the address to pick which one.

## Architecture

```mermaid
flowchart LR
    subgraph Ingest
        N[NIST 800-53 OSCAL JSON] --> C[Chunk by control]
        C --> E[Embed]
        E --> V[(Chroma)]
        K[CISA KEV JSON] --> D[(DuckDB raw tables)]
        S[Synthetic assets] --> D
        D --> B[dbt: staging, marts, tests]
        B --> M[(Marts)]
        B --> Y[Table and column docs]
    end
    Q[Question] --> R[Retriever]
    V --> R
    R --> P[Prompt with numbered passages]
    P --> L[LLM: Ollama or Anthropic]
    L --> A[Answer with control citations]
    M -. stage 2b .-> T[SQL tool]
    Y -. schema context .-> T
    T -. stage 3 .-> G[LangGraph router]
```

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,local]"        # add ",anthropic" for a hosted LLM
cp .env.example .env

copilot ingest nist                   # download, chunk, embed 800-53
copilot ingest kev                    # load KEV + synthetic assets into DuckDB

pip install -e ".[dbt]"               # dbt Core + the DuckDB adapter
(cd transform && dbt build)           # build and test the staging and mart models
copilot schema-docs                   # the table docs the SQL agent will be given

copilot search "failed login lockout" # retrieval only
copilot ask "What should happen after repeated failed login attempts?"
```

`copilot ask` needs an LLM. The default is a local [Ollama](https://ollama.com) server
(`ollama pull llama3.1:8b`). For a hosted model set `LLM_PROVIDER=anthropic`,
`LLM_MODEL=<model id>` and `ANTHROPIC_API_KEY` in `.env`.

## How stage 1 works

**Chunking.** The NIST catalog is structured data, so chunks follow its natural
boundaries: one chunk per control or enhancement (`AC-2`, `AC-2(1)`), with long
controls split into *statement* and *guidance*. Every chunk starts with a header
(`AC-7 Unsuccessful Logon Attempts (family: Access Control)`) so the embedding keeps
that context. Template placeholders in the source are resolved into readable text
such as `[Assignment: number]`. Result: 1,126 chunks covering 1,014 controls and enhancements.

**Embedding.** Pluggable via `EMBED_PROVIDER`:

| Provider | Use |
|---|---|
| `sentence-transformers` | Default. Local model, uses the GPU if available |
| `ollama` | Embeddings from a local Ollama server |
| `hash` | Bag-of-words hashing. No model, no network. For tests and as a lexical baseline |

**Retrieval and answering.** Cosine search in Chroma, top-k passages numbered into the
prompt, and the model is told to answer only from them and cite control IDs.

## Evals

```bash
python evals/run_retrieval_eval.py --k 5
```

`evals/golden_retrieval.jsonl` holds questions paired with the control that should come
back. The script reports **hit@k** and **MRR**.

| Embedder | hit@5 | MRR |
|---|---|---|
| `hash` (lexical baseline) | 0.67 | 0.52 |
| `BAAI/bge-small-en-v1.5` | 1.00 | 0.93 |

The baseline's misses are the interesting part: "failed **login**" vs the control's
"unsuccessful **logon**", "**malware**" vs "malicious code", "**patching**" vs "flaw
remediation". Word overlap cannot bridge those; a semantic embedding model should.

Ideas to push the score further: hybrid search (BM25 + dense), a reranker, query rewriting.

## Transformation layer (dbt)

Raw tables are loaded by Python. Everything after that is a dbt project in `transform/`,
running on DuckDB.

| Layer | Models | Purpose |
|---|---|---|
| Sources | `kev`, `assets`, `asset_software` | The raw tables, declared so dbt can track lineage |
| Staging (views) | `stg_kev`, `stg_assets`, `stg_asset_software` | Rename and type columns, nothing else |
| Marts (tables) | `fct_asset_exposure`, `asset_risk_summary` | Answer-ready tables for the SQL agent |
| Marts (incremental) | `kev_daily_additions` | Only processes days newer than what is already built |

What the project demonstrates:

- **23 data tests**: unique and not-null keys, accepted values, foreign-key relationships,
  and one hand-written rule (a due date cannot precede the listing date).
- **A unit test** that feeds made-up rows through `fct_asset_exposure` and checks the
  patched, overdue and days-overdue logic.
- **A seed** (`criticality_weights.csv`), **macros**, and a project **variable**
  (`as_of_date`) so overdue calculations are reproducible.
- **Docs as a product**: every model and column is described in YAML. `copilot schema-docs`
  reads dbt's manifest and turns those descriptions into the schema context for
  text-to-SQL, so the data dictionary has one source of truth.

```bash
cd transform
dbt build                                   # run models, seeds and tests in dependency order
dbt build --select fct_asset_exposure+      # one model and everything downstream
dbt build --vars '{as_of_date: 2026-06-01}' # change the reporting date
dbt docs generate && dbt docs serve         # browsable docs and lineage graph
```

Example question the marts answer directly:

```sql
-- Riskiest internet-facing production assets
select hostname, criticality, owner_team, overdue_exposures, open_ransomware_exposures, risk_score
from marts.asset_risk_summary
where is_internet_facing and environment = 'prod'
order by risk_score desc
limit 10;
```

`kev` is real CISA data. `assets` and `asset_software` are **synthetic**, generated from a
fixed seed so results are reproducible. Matching installs to KEV entries on vendor and
product name is a simplification: real systems match on CPE identifiers and version ranges.

Built and tested with dbt Core 1.12 and dbt-duckdb 1.11.

## Project layout

```
src/copilot/
  config.py        settings from env / .env
  embeddings.py    embedding backends
  llm.py           chat backends (Ollama, Anthropic)
  cli.py           `copilot` command
  ingest/nist.py   OSCAL catalog -> chunks
  ingest/kev.py    KEV + synthetic assets -> DuckDB
  rag/store.py     Chroma wrapper
  rag/answer.py    retrieve-then-generate
  sql/schema_docs.py  dbt manifest -> schema context for text-to-SQL
transform/         dbt project: sources, staging, marts, seeds, macros, tests
evals/             golden set + retrieval eval
guide/             20-module study guide (open.cmd / open.sh serve it locally)
tests/             offline tests (no network, no model)
```

## Development

```bash
ruff check . && pytest -q
```

## Data sources

- NIST SP 800-53 Rev. 5 OSCAL catalog: https://github.com/usnistgov/oscal-content
- CISA KEV catalog: https://www.cisa.gov/known-exploited-vulnerabilities-catalog

## License

MIT
