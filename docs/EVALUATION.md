# Evaluation: Experiments A, B and C

This document describes how the framework is evaluated and reports the measured results.
Every number in the Results section comes from a committed run directory under `results/`,
with its seed and command shown next to it. No number here was typed by hand.

## 1. Research questions

1. **RQ1 (efficiency).** Does risk-based validation reduce validation time compared with
   running the full suite for every change?
2. **RQ2 (effectiveness).** How many injected defects does risk-based validation still catch,
   and which ones does it miss?
3. **RQ3 (stability).** Do post-deployment verification and automatic rollback prevent faulty
   deployments from leaving the target unhealthy?

## 2. Experimental design

| Experiment | Validation | Deployment |
|---|---|---|
| A (baseline) | conventional: all six checks for every change (`validate.py --mode conventional`) | deploy, no verification, no rollback (`deploy.py --skip-verify`) |
| B | risk-based: only the checks the change's tier requires | deploy, no verification, no rollback |
| C | risk-based | deploy, verify `/health` (status and version), automatic rollback |

* **Workload.** `scripts/benchmark.py` generates `--runs` changes per tier (default 30, so 90
  changes) from a seed. Each change's factors are drawn around a tier-specific centre and
  accepted only if the exact integer classifier puts them in the intended tier.
* **Pairing.** A, B and C receive the *same* 90 changes, with the same injected defects and
  deployment faults. Each experiment registers its own copy of the change through the API.
  The three experiments are interleaved per change (D-023).
* **Validation defects (ground truth).** `round(defect_rate x runs)` changes per tier get a
  defect that exactly one check would catch (`INJECT_FAILURE`, test-only; the check still
  runs, then fails). Weights: unit 0.35, integration 0.25, dependency 0.15, smoke 0.15,
  configuration 0.10.
* **Deployment faults.** `round(fault_rate x runs)` changes per tier are released as a version
  named `v<N>-fault-<mode>`, which makes the sample app misbehave (`bad-health`,
  `bad-version`, `slow`, `crash`).
* **Checks are real.** Every executed check runs the real command (`pytest -m unit`,
  `compileall`, `pip check`, `pytest -m integration`, `pytest -m smoke`), so validation time
  is measured wall-clock time, not a simulation.
* **Approval.** HIGH changes (and, in A, every change, since A runs all six checks) are
  approved by `benchmark-bot` through the approvals API; there is no human in the loop.
* **Gate.** Before deploying, the harness asks the real deployment gate, like Jenkins does.
* **Recording.** Every change, validation result, approval and experiment run goes through
  the HTTP API into `experiment_runs`. Output files are built from what the API returns.

## 3. Metrics (Part E)

| Metric | Definition |
|---|---|
| Average validation time (s) | mean over changes of the summed `duration_ms` of the executed checks |
| Checks executed | checks that actually ran (SKIPPED excluded) per change |
| Failed changes detected | changes whose validation failed |
| Deployment success rate (%) | successful deployments / deployment attempts x 100, where *successful* means an independent `/health` probe after the pipeline finds the target UP on the new version (D-022) |
| Pipeline-reported success rate (%) | deployments the pipeline itself considered successful / attempts x 100 |
| Silent bad deployments | reported successful by the pipeline but unhealthy |
| Verification failures | deployments whose post-deployment verification failed (C only) |
| Rollback attempts / successes | automatic rollbacks, and those whose restored version verified (C only) |
| Target unhealthy after run | independent probe after the pipeline finds the target not healthy |
| Detection rate (%) | injected defects detected / injected defects x 100 |

Formulas:

* Validation Time Reduction (%) = ((Baseline - Proposed) / Baseline) x 100, with A as the
  baseline, computed for B vs A and C vs A, overall and per tier.
* Deployment Success Rate (%) = (Successful Deployments / Total Deployment Attempts) x 100.

## 4. Statistical method

For every group: mean, sample standard deviation and a 95% confidence interval
`mean +/- t(0.975, n-1) x sd / sqrt(n)`.

Validation times are compared **paired by change** (the same change in A and in B or C).
Two tests are reported:

* **Wilcoxon signed-rank test (primary).** The per-change differences are not expected to be
  normal: for HIGH changes A and B run the same checks, so the differences cluster at zero,
  while for LOW changes they are large and positive; failing fast on a defect also produces
  outliers. Wilcoxon does not assume normality. Zero differences are dropped (Wilcoxon's
  convention), ties get average ranks, and the p-value uses the normal approximation with tie
  correction, which is adequate for n >= 10 non-zero pairs (n = 30 per tier here).
* **Paired t-test (secondary).** Reported for comparability with other studies; with
  n = 30 pairs the t-test is fairly robust to non-normality, so agreement between the two
  tests strengthens a conclusion.

Both are implemented with the standard library (`scripts/stats.py`), tested against closed
forms and hand-computed values (`tests/unit/test_stats.py`). scipy was not added: the
computations are small, and keeping the framework dependency-free was a project rule.

## 5. Threats to validity

* **Synthetic workload.** Factor values, defect locations (which check would catch a defect)
  and fault modes are drawn from assumed distributions, not mined from a real change history.
  The detection results depend directly on the defect weights.
* **Injected faults and defects.** Defects are injected into the outcome of a check, not into
  code; real defects can be caught by several checks or by none. Deployment faults are four
  stylised failure modes of one sample service.
* **Single-host environment.** Framework, target and checks run on one laptop. Absolute times
  are specific to this machine; the relative reduction is the transferable result. Other
  processes on the machine add noise (mitigated by interleaving, D-023).
* **The checks validate this repository.** Every change runs the same real test suites, so
  per-check cost does not vary with the change's content as it would in practice.
* **Small N.** 30 changes per tier gives wide intervals for rare events (rollbacks, missed
  defects); those counts are reported as counts, not only as rates.
* **Automated approval.** Human approval latency is excluded from validation time.

## 6. Results

*Filled in from the committed run once it completes (see section 7).*

## 7. Reproducing

```bash
make benchmark                      # 30 per tier, seed 42 (about an hour)
make benchmark-quick                # 2 per tier, for a fast end-to-end check
python scripts/benchmark.py --runs 30 --seed 42 --defect-rate 0.2 --fault-rate 0.2
```

Each run writes `results/<timestamp>/` with `raw_runs.csv`, `summary.csv`, `timing.csv`,
`comparison.csv`, `defects.csv`, four PNG charts, `report.md` and `manifest.json` (seed,
command, git commit, Python version, every generated change). `summary.csv` is identical for
identical seeds; timings vary from run to run (D-021).
