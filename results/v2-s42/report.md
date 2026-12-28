# Benchmark results: bench-20261228T175146Z-s42

- Command: `python scripts/benchmark.py --extended --sample-only --runs 7 --seed 42 --fault-rate 0.29 --defect-rate 0.29 --out results/v2-s42`
- Seed: 42; runs per tier: 7; defect rate: 0.29; fault rate: 0.29
- Git commit: 6ad517b0252939c34e575eb73612d67df6238a95 (dirty); Python 3.12.14; Windows-10-10.0.19044-SP0
- Started 2026-12-28T17:51:46.165620+00:00, finished 2026-12-28T17:59:23.845333+00:00 (458 s)

## Validation time (s)

| Experiment | Tier | n | Mean | SD | 95% CI |
|---|---|---|---|---|---|
| A | LOW | 7 | 5.570 | 3.118 | 2.686 to 8.453 |
| A | MEDIUM | 7 | 5.727 | 2.646 | 3.281 to 8.174 |
| A | HIGH | 7 | 5.153 | 2.467 | 2.871 to 7.434 |
| A | ALL | 21 | 5.483 | 2.628 | 4.287 to 6.679 |
| B | LOW | 7 | 2.825 | 1.981 | 0.993 to 4.658 |
| B | MEDIUM | 7 | 4.519 | 2.283 | 2.408 to 6.630 |
| B | HIGH | 7 | 5.149 | 2.699 | 2.653 to 7.646 |
| B | ALL | 21 | 4.165 | 2.437 | 3.055 to 5.274 |
| C | LOW | 7 | 3.166 | 1.914 | 1.396 to 4.936 |
| C | MEDIUM | 7 | 4.684 | 2.738 | 2.152 to 7.216 |
| C | HIGH | 7 | 4.913 | 2.203 | 2.875 to 6.950 |
| C | ALL | 21 | 4.254 | 2.331 | 3.193 to 5.315 |

## Validation time reduction vs A (paired by change)

| Comparison | Tier | Pairs | A mean (s) | Proposed mean (s) | Reduction % | t-test p | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| B_vs_A | LOW | 7 | 5.570 | 2.825 | 49.28 | 0.029788 | 0.027992 |
| B_vs_A | MEDIUM | 7 | 5.727 | 4.519 | 21.09 | 0.205496 | 0.310494 |
| B_vs_A | HIGH | 7 | 5.153 | 5.149 | 0.07 | 0.979396 | 0.735317 |
| B_vs_A | ALL | 21 | 5.483 | 4.165 | 24.05 | 0.012472 | 0.020812 |
| C_vs_A | LOW | 7 | 5.570 | 3.166 | 43.15 | 0.027421 | 0.042522 |
| C_vs_A | MEDIUM | 7 | 5.727 | 4.684 | 18.23 | 0.320514 | 0.498962 |
| C_vs_A | HIGH | 7 | 5.153 | 4.913 | 4.66 | 0.197065 | 0.176296 |
| C_vs_A | ALL | 21 | 5.483 | 4.254 | 22.42 | 0.013218 | 0.014269 |

## Outcomes

| Exp | Tier | Runs | Avg checks | Failed detected | Deploy attempts | Success % (actual) | Success % (pipeline view) | Silent bad deploys | Verification failures | Rollbacks (ok) | Unhealthy after | Defects detected |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | LOW | 7 | 4.00 | 2 | 5 | 60.00 | 100.00 | 2 | 0 | 0 (0) | 2 | 2/2 |
| A | MEDIUM | 7 | 4.29 | 2 | 5 | 80.00 | 100.00 | 1 | 0 | 0 (0) | 1 | 2/2 |
| A | HIGH | 7 | 4.14 | 2 | 5 | 100.00 | 100.00 | 0 | 0 | 0 (0) | 0 | 2/2 |
| A | ALL | 21 | 4.14 | 6 | 15 | 80.00 | 100.00 | 3 | 0 | 0 (0) | 3 | 6/6 |
| B | LOW | 7 | 2.71 | 2 | 5 | 60.00 | 100.00 | 2 | 0 | 0 (0) | 2 | 2/2 |
| B | MEDIUM | 7 | 3.86 | 2 | 5 | 80.00 | 100.00 | 1 | 0 | 0 (0) | 1 | 2/2 |
| B | HIGH | 7 | 4.14 | 2 | 5 | 100.00 | 100.00 | 0 | 0 | 0 (0) | 0 | 2/2 |
| B | ALL | 21 | 3.57 | 6 | 15 | 80.00 | 100.00 | 3 | 0 | 0 (0) | 3 | 6/6 |
| C | LOW | 7 | 2.71 | 2 | 5 | 60.00 | 60.00 | 0 | 2 | 2 (2) | 0 | 2/2 |
| C | MEDIUM | 7 | 3.86 | 2 | 5 | 80.00 | 80.00 | 0 | 1 | 1 (1) | 0 | 2/2 |
| C | HIGH | 7 | 4.14 | 2 | 5 | 100.00 | 100.00 | 0 | 0 | 0 (0) | 0 | 2/2 |
| C | ALL | 21 | 3.57 | 6 | 15 | 80.00 | 80.00 | 0 | 3 | 3 (3) | 0 | 6/6 |

## Missed defects

None.

## Charts

![validation_time_by_tier.png](validation_time_by_tier.png)
![checks_executed.png](checks_executed.png)
![deployment_success_rate.png](deployment_success_rate.png)
![rollback_counts.png](rollback_counts.png)
