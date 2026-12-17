# NEXUS LAB

**Autonomous Agentic AI Research Laboratory** - a multi-agent system that runs
the full scientific loop: literature review, gap discovery, hypothesis
generation, pre-registered experiment design, sandboxed execution, statistical
analysis, adversarial critique, replication, evidence-linked reporting and
persistent research memory.

Python 3.11+ · FastAPI · SQLAlchemy · PyTorch · pytest

## Status

Full stack: backend agents/orchestration/sandbox/API plus a production frontend
(React + TypeScript + Vite) served by the API at `/` when built.

## Architecture

```
agents/           15 specialized agents (PI, literature, gap, hypothesis, design,
                  data, codegen, execution, stats, critic, replication, memory,
                  report, safety, meta) + registry + wire protocol
orchestration/    lifecycle state machine and the ResearchOrchestrator engine
experiments/      RL environments/algorithms, specs, codegen, sandbox runner,
                  executor, statistics, replication
sandbox/          static validation, subprocess backend, optional Docker backend
research/         statistics, content-addressed artifacts, academic sources
memory/           persistent research memory with verification policy + retrieval
knowledge_graph/  typed research graph (objective -> ... -> conclusion)
safety/           objective screening, prompt-injection defense, approvals,
                  emergency stop, budget guard
model_providers/  provider-agnostic LLM layer (mock, ollama, openai, anthropic,
                  gemini) with routing, fallback, caching and budgets
database/         SQLAlchemy models, engine/session helpers, migrations
server/           FastAPI application (projects, sessions, runs, approvals, ...)
nexus/            command line interface
frontend/         React + TypeScript research workspace (Vite)
tests/            pytest suite covering every module
```

Every agent-to-agent message is a validated `AgentMessage`; every finding is
linked to an artifact that provably exists; a failed run is recorded as failed,
never replaced by simulated success.

## Setup

```bash
uv sync                # or: python -m venv .venv && .venv/bin/pip install -e .

# frontend (Node.js 20+)
cd frontend && npm install
```

## Quickstart

```bash
# create the database schema
python -m nexus init-db

# list the 15 agents
python -m nexus agents

# run a small research session headlessly (auto-approving experiment gates)
python -m nexus research run \
  --objective "Study RL robustness under observation noise" \
  --smoke --auto-approve

# inspect / resume a session
python -m nexus status --session-id <id>
python -m nexus research resume --session-id <id> --max-steps 5

# serve the HTTP API + built frontend (docs at http://127.0.0.1:8000/docs)
python -m nexus serve
```

## Frontend

The research workspace lives in `frontend/` (React 19, TypeScript, Vite, no UI
framework - a hand-written design system in `src/styles/global.css`).

```bash
cd frontend
npm run dev        # Vite dev server on :5173, proxying /api to :8000
npm run build      # type-check + production bundle into frontend/dist
npm run lint       # ESLint
npm run test       # Vitest + Testing Library
```

When `frontend/dist` exists, the FastAPI app serves it at `/` (with SPA
fallback for client-side routes); `NEXUS_FRONTEND_DIST` points elsewhere if
needed. The UI covers the whole API surface: overview dashboard, projects and
sessions, objective composer, the 17-stage lifecycle, live agent monitoring,
message timeline, results and statistical charts, interactive knowledge graph,
memory search, artifact/report browser, approval center, emergency-stop
controls and system settings.

Authentication: set a token from the lock icon in the top bar (stored in
`localStorage`, sent as a Bearer header) when the API runs with `NEXUS_API_KEY`.

## HTTP API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness (public) |
| GET | `/api/settings` | effective settings (secrets stripped) |
| GET | `/api/agents`, `/api/agents/{id}` | agent roster |
| GET | `/api/models` | router mode and provider set |
| GET | `/api/stats` | global counters |
| POST/GET | `/api/projects` | create / list projects |
| POST | `/api/projects/{id}/sessions` | create a research session |
| GET | `/api/sessions` | list sessions |
| GET | `/api/sessions/{id}` | session detail + checkpoint keys |
| POST | `/api/sessions/{id}/run` | drive the lifecycle (optionally `max_steps`) |
| POST | `/api/sessions/{id}/resume` | resume a paused session |
| POST | `/api/sessions/{id}/pause` / `cancel` | operator controls |
| GET | `/api/sessions/{id}/tasks` / `messages` | agent task and message log |
| GET | `/api/sessions/{id}/artifacts` | evidence artifacts |
| GET | `/api/sessions/{id}/graph` | knowledge graph |
| GET | `/api/sessions/{id}/memory?q=` | research memory (optional semantic query) |
| GET | `/api/approvals` | human approval queue |
| POST | `/api/approvals/{id}/decide` | approve / reject |
| GET | `/api/artifacts/{id}` / `/content` | artifact metadata / content |
| GET/POST | `/api/controls`, `/api/controls/emergency-stop` | global safety controls |

Authentication is optional: set `NEXUS_API_KEY` (or `api_key` in a profile) and
send `Authorization: Bearer <key>`. Requests are rate limited per client.

## Configuration

Precedence: environment variables (`NEXUS_` prefix, `__` for nesting) > `.env`
> YAML profile (`configs/default.yaml`, `configs/production.yaml`) > defaults.

```bash
NEXUS_PROFILE=production python -m nexus serve
NEXUS_MODELS__MODE=hybrid NEXUS_API_PORT=9000 python -m nexus serve
```

API keys are read from the environment only and never serialized to clients.

## Safety model

- objectives are screened before any work starts (allow / require approval / block);
- generated code is statically validated and executed only inside the sandbox;
- experiments and sensitive operations require human approval;
- an emergency stop and per-session budgets are enforced by the orchestrator;
- unverified statements can never be promoted to confirmed knowledge;
- claims stay `INFERRED`/`UNVERIFIED` until independent replication.

## Testing and quality gates

```bash
.venv/bin/python -m pytest        # full suite (unit + integration, real sandbox runs)
.venv/bin/ruff check .            # lint
.venv/bin/mypy .                 # types
cd frontend && npm run lint && npm run test && npm run build   # frontend gates
```

## Known limitations

- macOS subprocess sandbox cannot guarantee network isolation (documented in
  `sandbox/subprocess_backend.py`); the Docker backend provides stronger
  isolation when a daemon is available.
- The grid-navigation environment and small CPU MLPs are a demonstration
  substrate, not a general-purpose compute cluster.
- Rebuilding the frontend requires Node.js 20+ (the runtime itself does not).
