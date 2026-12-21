# Benchmark results: bench-20261221T173838Z-s42

- Command: `python scripts/benchmark.py --runs 30 --seed 42 --out '/Users/kshitij/Desktop/Bits project/results/full-n30-s42'`
- Seed: 42; runs per tier: 30; defect rate: 0.2; fault rate: 0.2
- Git commit: fe9c261d950aeccb94212ac322066f034e691830; Python 3.9.6; macOS-27.3-arm64-arm-64bit
- Started 2026-12-21T17:38:38.987700+00:00, finished 2026-12-21T18:36:02.877264+00:00 (3444 s)

## Validation time (s)

| Experiment | Tier | n | Mean | SD | 95% CI |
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

## Validation time reduction vs A (paired by change)

| Comparison | Tier | Pairs | A mean (s) | Proposed mean (s) | Reduction % | t-test p | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| B_vs_A | LOW | 30 | 18.879 | 1.800 | 90.47 | 0.000000 | 0.000002 |
| B_vs_A | MEDIUM | 30 | 18.739 | 7.264 | 61.23 | 0.000000 | 0.000003 |
| B_vs_A | HIGH | 30 | 19.346 | 19.230 | 0.60 | 0.351612 | 0.477947 |
| B_vs_A | ALL | 90 | 18.988 | 9.431 | 50.33 | 0.000000 | 0.000000 |
| C_vs_A | LOW | 30 | 18.879 | 1.805 | 90.44 | 0.000000 | 0.000002 |
| C_vs_A | MEDIUM | 30 | 18.739 | 7.333 | 60.87 | 0.000000 | 0.000003 |
| C_vs_A | HIGH | 30 | 19.346 | 19.111 | 1.21 | 0.111456 | 0.245190 |
| C_vs_A | ALL | 90 | 18.988 | 9.417 | 50.41 | 0.000000 | 0.000000 |

## Outcomes

| Exp | Tier | Runs | Avg checks | Failed detected | Deploy attempts | Success % (actual) | Success % (pipeline view) | Silent bad deploys | Verification failures | Rollbacks (ok) | Unhealthy after | Defects detected |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | LOW | 30 | 4.70 | 6 | 24 | 75.00 | 100.00 | 6 | 0 | 0 (0) | 6 | 6/6 |
| A | MEDIUM | 30 | 4.67 | 6 | 24 | 83.33 | 100.00 | 4 | 0 | 0 (0) | 4 | 6/6 |
| A | HIGH | 30 | 4.70 | 6 | 24 | 83.33 | 100.00 | 4 | 0 | 0 (0) | 4 | 6/6 |
| A | ALL | 90 | 4.69 | 18 | 72 | 80.56 | 100.00 | 14 | 0 | 0 (0) | 14 | 18/18 |
| B | LOW | 30 | 2.00 | 1 | 29 | 79.31 | 100.00 | 6 | 0 | 0 (0) | 6 | 1/6 |
| B | MEDIUM | 30 | 3.83 | 5 | 25 | 84.00 | 100.00 | 4 | 0 | 0 (0) | 4 | 5/6 |
| B | HIGH | 30 | 4.70 | 6 | 24 | 83.33 | 100.00 | 4 | 0 | 0 (0) | 4 | 6/6 |
| B | ALL | 90 | 3.51 | 12 | 78 | 82.05 | 100.00 | 14 | 0 | 0 (0) | 14 | 12/18 |
| C | LOW | 30 | 2.00 | 1 | 29 | 79.31 | 79.31 | 0 | 6 | 6 (6) | 0 | 1/6 |
| C | MEDIUM | 30 | 3.83 | 5 | 25 | 84.00 | 84.00 | 0 | 4 | 4 (4) | 0 | 5/6 |
| C | HIGH | 30 | 4.70 | 6 | 24 | 83.33 | 83.33 | 0 | 4 | 4 (4) | 0 | 6/6 |
| C | ALL | 90 | 3.51 | 12 | 78 | 82.05 | 82.05 | 0 | 14 | 14 (14) | 0 | 12/18 |

## Missed defects

| Experiment | Spec | Tier | Defect in | Check was planned |
|---|---|---|---|---|
| B | 15 | LOW | dependency_validation | no |
| B | 17 | LOW | expanded_smoke_tests | no |
| B | 20 | LOW | integration_tests | no |
| B | 22 | LOW | dependency_validation | no |
| B | 29 | LOW | integration_tests | no |
| B | 45 | MEDIUM | expanded_smoke_tests | no |
| C | 15 | LOW | dependency_validation | no |
| C | 17 | LOW | expanded_smoke_tests | no |
| C | 20 | LOW | integration_tests | no |
| C | 22 | LOW | dependency_validation | no |
| C | 29 | LOW | integration_tests | no |
| C | 45 | MEDIUM | expanded_smoke_tests | no |

## Charts

![validation_time_by_tier.png](validation_time_by_tier.png)
![checks_executed.png](checks_executed.png)
![deployment_success_rate.png](deployment_success_rate.png)
![rollback_counts.png](rollback_counts.png)
