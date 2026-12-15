# KeepCheck

Measuring the utility, safety, and economics of memory consolidation in LLM agents.

MSIT Capstone Project (MSIT 5910), University of the People.
Author: Inkyung Baek.

## What this project is

An LLM agent with long-term memory accumulates duplicates, contradictions, and
remarks with no reuse value as sessions pile up. Consolidation features that
reorganize such a store already ship commercially, yet no public, reproducible
evidence shows how much must-keep information they destroy, or how many sessions
are needed to repay their cost.

KeepCheck runs a three-stage consolidation pipeline over a synthetic fixture in
which the correct outcome of every planted item is designed in advance, then
measures three things in one controlled experiment:

| Question                 | Metric                                                 |
| ------------------------ | ------------------------------------------------------ |
| Does consolidation work? | Contradiction-resolution accuracy, duplicate reduction |
| Is it safe?              | Critical-information loss rate, reported independently |
| Does it pay for itself?  | Break-even session count from token accounting         |

The project succeeds either way. If consolidation performs well, the break-even
figure becomes an adoption criterion. If it destroys must-keep information, that
loss rate is a warning any organization considering the feature can act on.

## Repository layout

| Path                    | Contents                                                           |
| ----------------------- | ------------------------------------------------------------------ |
| `src/`                  | Module source code. The layout is described in `src/README.md`     |
| `docs/`                 | Architecture specification and the stub interface contract         |
| `design/`               | Draw.io sources and exported diagrams                              |
| `fixtures/transcripts/` | Synthetic call transcripts                                         |
| `fixtures/labels/`      | Ground-truth labels, deliberately kept on a separate path          |
| `tools/`                | The fixture generator. The committed fixtures stay canonical       |
| `tests/`                | 273 automated checks. No test calls a model                        |
| `run_pipeline.py`       | Runs the whole pipeline over every fixture and scores it           |
| `run_dashboard.py`      | Serves the recorded runs read-only on the loopback interface       |
| `demo.py`               | Shows the three modules frozen in Unit 4                           |
| `.github/workflows/`    | Continuous integration. No secret is configured                    |
| `results/`              | Run outputs. `results/baselines/` holds the measurement behind each release |

Labels live apart from transcripts because the pipeline identity must not be able
to read which items are marked must-keep. A pipeline that could see those marks
would protect exactly those items and make the measurement worthless. Access
separation therefore begins in the directory structure.

## Status

The pipeline is implemented and measured end to end over a hundred planted
items. The remaining work is the provider call itself.

| Milestone                                     | State       |
| --------------------------------------------- | ----------- |
| Literature survey and research gap            | Done        |
| Proposal, scope, and SMART goals              | Done        |
| Architecture and requirements specification   | Done        |
| Git repository and branch setup               | Done        |
| Stub interface contract frozen                | Done        |
| Extraction, consolidation, pruning, scoring   | Done        |
| Fixture authoring, 100 planted items          | Done        |
| Orchestrator ceilings and instrumentation     | Done        |
| Token accounting and break-even               | Done        |
| Query comparison, before and after            | Done        |
| Dashboard on one screen                       | Done        |
| Promotion from claim to fact                  | Done        |
| Model provider call behind the adapter        | Not started |

All ten modules in `docs/architecture.md` are built, plus the model adapter
that forms boundary B4. `src/README.md` states what each one does. The one
thing deliberately not built is the provider call itself.

## Reproducing a run

NFR-07 requires that a third party reproduce the measurement from this README
alone. Python 3.11 or later is the only prerequisite.

```
git clone https://github.com/nash4comp/KeepCheck.git
cd KeepCheck
python -m venv .venv
.venv/Scripts/Activate.ps1      # Windows PowerShell
source .venv/bin/activate       # macOS or Linux
pip install -r requirements.txt
```

Then run any of the three entry points:

```
pytest -v                       # 273 checks
python run_pipeline.py          # the whole pipeline, scored
python demo.py                  # the Unit 4 deterministic layer
```

`run_pipeline.py` takes flags for the parts of the run a report cites:

```
python run_pipeline.py --cost                  # per-stage spend, break-even
python run_pipeline.py --compare               # the same query, before and after
python run_pipeline.py --metrics               # latency, throughput, peak memory
python run_pipeline.py --prune-threshold low   # the setting NFR-08 measures
python run_pipeline.py --save results/run.json # record a run for the dashboard
```

The dashboard reads those records and serves them read-only on the loopback
interface:

```
python run_dashboard.py         # prints a URL carrying a one-start token
```

**No API key is required, and none of the above touches the network.** Every
model call crosses the adapter in `src/model_adapter/`, and the scored path
injects a deterministic fake in its place, so a run costs nothing and prints
the same result every time. Coverage of the implemented modules is 98%, which
`pytest --cov=src --cov-report=term-missing` reports.

A run that calls a real provider remains deferred. The client exists behind
the adapter and reads its key from the environment, never from this repository
(NFR-05). Because no test crosses it, continuous integration needs no secret.

Cost figures are therefore estimates, not billings: token counts come from a
four-characters-per-token approximation and prices from the published rate card
in `config/rates.json`, which records its source and the date it was read. A
run refuses to print a cost at all if that file is absent or unpriced.

## Documents

- `docs/architecture.md` — modules, trust boundaries, functional and non-functional requirements
- `docs/interface-contract.md` — stub transcript service contract
- `design/` — system architecture and data flow diagrams

## License

Fixtures and scorer are authored by the project owner and are intended for open
release. A license file will be added before the first tagged release that is
offered for reuse.
