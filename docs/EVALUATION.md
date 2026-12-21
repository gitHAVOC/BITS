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

<!-- RESULTS:START -->

Source: [`results/full-n30-s42/`](../results/full-n30-s42/) (generated by `scripts/render_evaluation.py results/full-n30-s42`).

* Command: `python scripts/benchmark.py --runs 30 --seed 42 --out '/Users/kshitij/Desktop/Bits project/results/full-n30-s42'` (seed **42**, 30 changes per tier, defect rate 0.2, fault rate 0.2)
* Code: commit `fe9c261d95`; Python 3.9.6; macOS-27.3-arm64-arm-64bit; wall clock 3444 s

### 6.1 Validation time (RQ1)

| Experiment | Tier | n | Mean (s) | SD (s) | 95% CI (s) |
|---|---|---|---|---|---|
| A | LOW | 30 | 18.879 | 7.050 | 16.246 to 21.512 |
| A | MEDIUM | 30 | 18.739 | 7.102 | 16.087 to 21.391 |
| A | HIGH | 30 | 19.346 | 6.337 | 16.979 to 21.712 |
| A | ALL | 90 | 18.988 | 6.766 | 17.571 to 20.405 |
| B | LOW | 30 | 1.800 | 0.119 | 1.756 to 1.844 |
| B | MEDIUM | 30 | 7.264 | 1.932 | 6.543 to 7.986 |
| B | HIGH | 30 | 19.230 | 6.289 | 16.882 to 21.578 |
| B | ALL | 90 | 9.431 | 8.227 | 7.708 to 11.155 |
| C | LOW | 30 | 1.805 | 0.108 | 1.765 to 1.845 |
| C | MEDIUM | 30 | 7.333 | 2.129 | 6.538 to 8.128 |
| C | HIGH | 30 | 19.111 | 6.211 | 16.792 to 21.431 |
| C | ALL | 90 | 9.417 | 8.168 | 7.706 to 11.128 |

Validation Time Reduction against A, paired by change:

| Comparison | Tier | Pairs | A mean (s) | Proposed mean (s) | Reduction | Wilcoxon p (primary) | Paired t p |
|---|---|---|---|---|---|---|---|
| B vs A | LOW | 30 | 18.879 | 1.800 | 90.47% | 0.000002 | < 0.000001 |
| B vs A | MEDIUM | 30 | 18.739 | 7.264 | 61.23% | 0.000003 | < 0.000001 |
| B vs A | HIGH | 30 | 19.346 | 19.230 | 0.60% | 0.477947 | 0.351612 |
| B vs A | ALL | 90 | 18.988 | 9.431 | 50.33% | < 0.000001 | < 0.000001 |
| C vs A | LOW | 30 | 18.879 | 1.805 | 90.44% | 0.000002 | < 0.000001 |
| C vs A | MEDIUM | 30 | 18.739 | 7.333 | 60.87% | 0.000003 | < 0.000001 |
| C vs A | HIGH | 30 | 19.346 | 19.111 | 1.21% | 0.245190 | 0.111456 |
| C vs A | ALL | 90 | 18.988 | 9.417 | 50.41% | < 0.000001 | < 0.000001 |

![Validation time by tier](../results/full-n30-s42/validation_time_by_tier.png)

### 6.2 Checks executed and defect detection (RQ2)

| Experiment | Tier | Avg checks executed | Failed changes detected | Defects detected / injected | Detection rate |
|---|---|---|---|---|---|
| A | LOW | 4.70 | 6 | 6 / 6 | 100.0% |
| A | MEDIUM | 4.67 | 6 | 6 / 6 | 100.0% |
| A | HIGH | 4.70 | 6 | 6 / 6 | 100.0% |
| A | ALL | 4.69 | 18 | 18 / 18 | 100.0% |
| B | LOW | 2.00 | 1 | 1 / 6 | 16.7% |
| B | MEDIUM | 3.83 | 5 | 5 / 6 | 83.3% |
| B | HIGH | 4.70 | 6 | 6 / 6 | 100.0% |
| B | ALL | 3.51 | 12 | 12 / 18 | 66.7% |
| C | LOW | 2.00 | 1 | 1 / 6 | 16.7% |
| C | MEDIUM | 3.83 | 5 | 5 / 6 | 83.3% |
| C | HIGH | 4.70 | 6 | 6 / 6 | 100.0% |
| C | ALL | 3.51 | 12 | 12 / 18 | 66.7% |

Missed defects (12 rows, from `defects.csv`):

| Experiment | Change (spec) | Tier | Defect would be caught by | Check in the tier's plan |
|---|---|---|---|---|
| B | 15 | LOW | `dependency_validation` | no |
| B | 17 | LOW | `expanded_smoke_tests` | no |
| B | 20 | LOW | `integration_tests` | no |
| B | 22 | LOW | `dependency_validation` | no |
| B | 29 | LOW | `integration_tests` | no |
| B | 45 | MEDIUM | `expanded_smoke_tests` | no |
| C | 15 | LOW | `dependency_validation` | no |
| C | 17 | LOW | `expanded_smoke_tests` | no |
| C | 20 | LOW | `integration_tests` | no |
| C | 22 | LOW | `dependency_validation` | no |
| C | 29 | LOW | `integration_tests` | no |
| C | 45 | MEDIUM | `expanded_smoke_tests` | no |

![Checks executed](../results/full-n30-s42/checks_executed.png)

### 6.3 Deployment stability (RQ3)

| Experiment | Tier | Deploy attempts | Success (actual) | Success (pipeline view) | Silent bad deployments | Verification failures | Rollbacks (verified) | Unhealthy after run |
|---|---|---|---|---|---|---|---|---|
| A | LOW | 24 | 75.00% | 100.00% | 6 | 0 | 0 (0) | 6 |
| A | MEDIUM | 24 | 83.33% | 100.00% | 4 | 0 | 0 (0) | 4 |
| A | HIGH | 24 | 83.33% | 100.00% | 4 | 0 | 0 (0) | 4 |
| A | ALL | 72 | 80.56% | 100.00% | 14 | 0 | 0 (0) | 14 |
| B | LOW | 29 | 79.31% | 100.00% | 6 | 0 | 0 (0) | 6 |
| B | MEDIUM | 25 | 84.00% | 100.00% | 4 | 0 | 0 (0) | 4 |
| B | HIGH | 24 | 83.33% | 100.00% | 4 | 0 | 0 (0) | 4 |
| B | ALL | 78 | 82.05% | 100.00% | 14 | 0 | 0 (0) | 14 |
| C | LOW | 29 | 79.31% | 79.31% | 0 | 6 | 6 (6) | 0 |
| C | MEDIUM | 25 | 84.00% | 84.00% | 0 | 4 | 4 (4) | 0 |
| C | HIGH | 24 | 83.33% | 83.33% | 0 | 4 | 4 (4) | 0 |
| C | ALL | 78 | 82.05% | 82.05% | 0 | 14 | 14 (14) | 0 |

![Deployment success rate](../results/full-n30-s42/deployment_success_rate.png)
![Rollback counts](../results/full-n30-s42/rollback_counts.png)

### 6.4 Key figures

* **RQ1.** Risk-based validation cut mean validation time from 18.99 s to 9.43 s per change (**50.3%**, Wilcoxon p < 0.000001; C vs A 50.4%). By tier: LOW 90.5% (p 0.000002), MEDIUM 61.2% (p 0.000003), HIGH 0.6% (p 0.477947, not significant: HIGH runs the same checks as A).
* **RQ2.** Conventional validation detected 18 of 18 injected defects; risk-based detected 12 of 18 (66.7%). Every miss was a defect in a check the change's tier does not plan; no defect was missed by a check that ran.
* **RQ3.** Without verification (A, B) the pipeline reported 100% success while 14 (A) and 14 (B) deployments left the target unhealthy. With verification and automatic rollback (C), 14 faulty deployments were caught, 14 of 14 rollbacks verified, and **0** runs ended unhealthy; the pipeline-reported success rate (82.05%) equalled the actual one.

<!-- RESULTS:END -->

### 6.5 Discussion

* **Efficiency (RQ1).** The saving comes entirely from not running checks a tier does not
  require. LOW changes skip the dependency, integration and smoke suites, which dominate the
  cost (the smoke suite starts real services), so they gain most; HIGH changes run the same
  checks as the baseline, so their difference is noise and is correctly not significant. The
  overall figure therefore depends on the tier mix: the workload here has equal numbers of
  LOW, MEDIUM and HIGH changes.
* **Effectiveness (RQ2).** The time saving is bought with detection: defects that only a
  skipped check would catch escape. In this run every escaped defect belongs to that category
  (the table lists each one), and none was missed by a check that ran. Whether the trade-off
  is acceptable depends on how well the risk score predicts where defects are; this workload
  assigns defect locations independently of the tier, which is the pessimistic case for
  risk-based selection.
* **Stability (RQ3).** Verification and rollback do not make a bad release succeed: the
  actual success rate of B and C is identical, because the same faulty releases are attempted.
  What changes is the end state and the honesty of the pipeline: without verification every
  faulty release is reported as a success and stays deployed; with it, each is detected,
  rolled back and verified, and the reported and actual success rates agree.
* **Escaped defects still deploy.** In B and C the changes whose defect escaped validation
  were deployed (more deploy attempts than in A). The sample app does not model those defects,
  so they do not show up as unhealthy end states; in a real system some would.
* **Fail-fast.** Conventional validation stops at the first failing check, which is why A's
  average is below five executed checks.

## 6.6 Reproducibility check

The same command was run twice from the same pinned commit:
`python scripts/benchmark.py --runs 3 --seed 7` (outputs `results/repro-n3-s7-a/` and
`results/repro-n3-s7-b/`). The two `summary.csv` files are byte-for-byte identical (checked
with `cmp`); the two `timing.csv` files differ, as wall-clock times must (D-021).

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
