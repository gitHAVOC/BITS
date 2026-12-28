# Limitations

What remains simplified in this prototype, and what a production version would change.

## Platform
* **SQLite, single node.** One database file, WAL mode, one API process. No replication, no
  backups, no concurrent writers at scale. Production: PostgreSQL with migrations managed by
  a tool such as Alembic.
* **In-memory rate limiting.** The token buckets live in one process and reset on restart.
  Several API instances would each enforce their own limit. Production: a shared store or the
  API gateway.
* **No TLS.** Services listen on 127.0.0.1 over HTTP; API keys would travel in clear on a
  network. Production: TLS termination in front of the API.

## Security
* **SHA-256 key hashes.** Acceptable for long random keys, but production should use a slow
  KDF (argon2id or bcrypt) and a secrets manager. Keys are managed by a CLI with direct
  database access, not an admin API.
* **Coarse roles.** Three roles; no per-project scoping, no separation of duties (an admin can
  approve its own change), no key expiry.
* **Approval identity is the key.** A shared Jenkins approver key records the Jenkins user only
  as `on_behalf_of`; true per-person identity needs SSO.

## Deployment
* **Staging.** The local adapter switches a version marker. The artifact adapter releases the storefront and catalogue on a running host. IIS remains an optional external integration.
* **Verification.** The sample probes cover health, version, storefront and one order calculation. Browser rendering and load testing are outside these probes.
* **Rollback depth is one step.** The local adapter keeps one backup; the artifact and IIS
  adapters remember one previous release.

## Validation and risk
* **Checks validate this repository.** Every change runs the same real test suites; the cost
  and outcome of a check do not depend on the change's content.
* **Risk factors are entered by hand.** Impact, complexity, criticality and history are inputs,
  not derived from code metrics, ownership or incident history. Administrators may revise the default weights, thresholds and additive change-type rules. There is no calibration against production incidents.
* **Test selection.** Tier minimums are fixed. Type-specific rules select from the existing suites.

## Evaluation
* **Synthetic workload.** Factor distributions, defect locations and fault modes are assumed
  (`docs/EVALUATION.md`, threats to validity). Defects are injected into check outcomes, not
  code.
* **Single machine, small N.** Absolute times are machine-specific; 30 changes per tier gives
  wide intervals for rare events.
* **Approval latency excluded.** The harness approves instantly.

## Tooling
* **Python 3.9 locally.** The code targets 3.9 to 3.12; the CI matrix covers 3.11 and 3.12,
  and local work used 3.9 (D-001).
* **Jenkins.** V2 was exercised on local Windows staging using the artifact adapter. See [the v2 guide](V2.md).
