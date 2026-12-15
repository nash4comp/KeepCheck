# Run outputs

Two kinds of thing live here, and they are versioned differently.

| Path                  | Versioned | What it is                                               |
| --------------------- | --------- | -------------------------------------------------------- |
| `results/*.json`      | No        | Output of an ad-hoc run. Regenerate it, do not keep it    |
| `results/baselines/`  | Yes       | The measurement that backs a tagged release               |

An ad-hoc run is not worth keeping. It is reproducible from the fixtures, and
its timing figures differ between runs on the same machine, so committing them
would record noise as history.

A baseline is different. When a report states a loss rate, that figure has to
stay where a reader can find it, next to the code and the fixtures that produced
it. The baseline directory is therefore part of the release it belongs to, in
the sense Summers (2020, section 8.2) gives the term: a product that has been
reviewed and agreed and that serves as the basis for further development.

## Reproducing a baseline

```
git checkout v0.3.0
pip install -r requirements.txt
python -m src.orchestrator --fixtures all --metrics --cost
```

Accuracy figures are deterministic and must match the baseline exactly. Timing
and memory figures are not, and are reported as a median over repeated runs with
the first run discarded; the baseline records every run so that the spread stays
visible rather than averaged away.
