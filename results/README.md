# Run outputs

Two kinds of thing live here, and they are versioned differently.

| Path                  | Versioned | What it is                                                |
| --------------------- | --------- | --------------------------------------------------------- |
| `results/*.json`      | No        | Output of an ad-hoc run. Regenerate it, do not keep it     |
| `results/baselines/`  | Yes       | The measurement that backs a tagged release                |
| `results/summary.csv` | Yes       | The results table, as data                                 |
| `results/summary.md`  | Yes       | The same table with its basis, and the qualitative measure |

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
pip install -r requirements.txt
python tools/make_summary.py
```

That rewrites both baselines and both summary files from live runs. It runs the
pipeline three times at each of two prune thresholds, and it is the accuracy
figures rather than the timings that do the work: they must be identical across
all three, and the generator stops without writing anything if any of them
moved. A figure that changes between identical runs is not a measurement.

Timing and memory are not deterministic, so they are reported as the median of
the three. Every individual reading is kept in the baseline record, under
`wall_seconds_each` and `peak_python_bytes_each`, so the spread stays visible
rather than averaged away.

The second threshold stops the run with exit code 2, because raising it one
notch above the default destroys must-keep items. That is the outcome NFR-08
exists to measure and not a failure of the generator. It is also the only
setting at which loss is non-zero, so the stratum comparison in the summary
comes entirely from that stopped run.

The two tagged releases before this one were measured on smaller fixtures and
their figures are not comparable with these.
