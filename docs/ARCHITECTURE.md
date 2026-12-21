# Architecture

## Components

```mermaid
flowchart LR
    subgraph CI["Jenkins pipeline (Jenkinsfile)"]
        J1[Setup + Environment Checks] --> J2[Retrieve Risk Policy]
        J2 --> J3[Risk-Based Validation]
        J3 --> J4{HIGH?}
        J4 -- yes --> J5[Manual Approval]
        J4 -- no --> J6[Gate Check]
        J5 --> J6
        J6 --> J7[Deployment + verify + auto-rollback]
        J7 --> J8[Post-Deployment Verification]
    end

    subgraph Scripts["scripts/"]
        V[validate.py<br/>risk-based or conventional]
        D[deploy.py<br/>gate, retries, exit codes, history]
        F[fwctl.py<br/>JSON helper for CI]
        A[adapters/<br/>local · artifact · iis]
        B[benchmark.py<br/>Experiments A, B, C]
    end

    subgraph API["Framework API (FastAPI, app/)"]
        R[risk.py<br/>integer-exact scoring + policy]
        G[gate.py<br/>deployment gate]
        AU[auth.py + ratelimit.py<br/>API keys, roles]
        RE[reports.py]
        DB[(SQLite<br/>migrations, append-only audit)]
        DASH[/dashboard<br/>static HTML + JS/]
    end

    T[Sample app :9000<br/>/health + fault injection]

    J3 --> V
    J2 --> F
    J5 --> F
    J6 --> F
    J7 --> D
    V -- "X-API-Key" --> API
    F --> API
    D --> API
    D --> A --> T
    B --> V
    B --> D
    B --> API
    R --> DB
    G --> DB
    RE --> DB
    DASH --> API
```

* **Framework API** (`app/`): registers changes, scores risk (`app/risk.py`), maps tier to
  policy, stores validation results, approvals, pipeline and experiment runs, evaluates the
  deployment gate (`app/gate.py`), and keeps the append-only audit trail. Authentication and
  role checks are FastAPI dependencies (`app/auth.py`); writes are rate limited.
* **Validation runner** (`scripts/validate.py`): asks the API for the policy, runs only the
  required checks (or all six in `conventional` mode), times each and posts the evidence.
* **Deployment controller** (`scripts/deploy.py`): checks the gate, activates the version
  through an adapter, verifies `/health`, rolls back automatically, logs a bounded history.
* **Adapters** (`scripts/adapters/`): local version file, versioned artifact directories, IIS
  staging site.
* **Sample app** (`sample_app/`): the deployment target; reports its version and can inject
  faults.
* **Jenkins** orchestrates; **the harness** (`scripts/benchmark.py`) drives the same
  components for the experiments.

## (a) Change registration to policy

```mermaid
sequenceDiagram
    actor Dev as Submitter
    participant API as Framework API
    participant Risk as risk.py
    participant DB as SQLite
    Dev->>API: POST /api/changes {title, factors} + X-API-Key
    API->>API: authenticate key, role submitter, rate limit
    API->>Risk: calculate_risk(impact, complexity, criticality, history)
    Risk-->>API: total = 35i + 25c + 25k + 15h (integer) -> score, tier
    API->>DB: INSERT changes + audit CHANGE_CREATED (same transaction)
    API-->>Dev: 201 {change_id, risk_score, risk_level, policy}
    Dev->>API: GET /api/changes/{id}/policy
    API-->>Dev: {required_checks, manual_approval_required}
```

## (b) Risk-based validation

```mermaid
sequenceDiagram
    participant J as Jenkins
    participant V as validate.py
    participant API as Framework API
    participant P as pytest / pip / compileall
    J->>V: validate.py --change-id N [--mode risk-based]
    V->>API: GET /api/changes/N/policy
    API-->>V: required checks for the tier
    loop each required check (in policy order)
        alt earlier check failed
            V->>API: POST validation-runs SKIPPED "skipped after earlier failure"
        else manual_approval
            V->>API: POST validation-runs SKIPPED "handled by pipeline approval gate"
        else runnable check
            V->>P: run command (pytest -m unit | integration | smoke, ...)
            P-->>V: exit code + output (timed)
            V->>API: POST validation-runs {status, evidence, duration_ms, mode, run_id}
        end
    end
    V-->>J: exit 0 (all passed) / 1 (a check failed) / 2 (API error)
```

## (c) HIGH-risk approval gate

```mermaid
sequenceDiagram
    actor Approver
    participant J as Jenkins
    participant API as Framework API
    participant Gate as gate.py
    J->>Approver: input: DECISION + JUSTIFICATION (submitterParameter APPROVER)
    Approver-->>J: APPROVED / REJECTED
    J->>API: POST /approvals (approver-role key, on_behalf_of = Jenkins user)
    API->>API: approver := key name; audit APPROVAL_*
    J->>API: GET /api/changes/N/gate
    API->>Gate: latest valid result per required check + latest approval
    Gate-->>API: {allowed, passed, failed, missing, approval, reasons}
    alt allowed
        API-->>J: allowed: true -> Deployment stage
    else closed
        API-->>J: allowed: false -> stage fails, deployment BLOCKED
    end
```

## (d) Deploy, verify and roll back

```mermaid
sequenceDiagram
    participant J as Jenkins
    participant D as deploy.py
    participant API as Framework API
    participant A as Adapter
    participant T as Target /health
    J->>D: deploy --change-id N --version vX --adapter local|artifact|iis
    D->>API: GET gate (fails closed if unreachable)
    alt gate closed and no --force
        D-->>J: exit 3
    end
    D->>A: deploy(vX)  (remember previous)
    alt switch not possible
        D-->>J: exit 4 (nothing changed)
    end
    loop up to retries + 1, exponential backoff
        D->>T: GET /health
        T-->>D: {status, version}
    end
    alt UP and version == vX
        D-->>J: exit 0
    else verification failed
        D->>A: rollback()
        D->>T: verify previous version
        alt previous verified
            D-->>J: exit 1 (rolled back)
        else
            D-->>J: exit 2 (rollback failed)
        end
    end
    J->>API: post { always }: POST pipeline-runs (statuses, duration) once
```

## Deployment (prototype)

```mermaid
flowchart TB
    subgraph Host["Single host (developer laptop or build agent)"]
        Jenkins["Jenkins controller/agent<br/>workspace venv (.venv)"]
        API["uvicorn app.main:app<br/>127.0.0.1:8000"]
        Sample["uvicorn sample_app.main:app<br/>127.0.0.1:9000"]
        Data[("data/framework.db<br/>data/*_version.txt")]
        Art[("artifacts/&lt;version&gt;/<br/>artifacts/current")]
    end
    IIS["Windows host: IIS staging site<br/>(IIS adapter, optional)"]
    Browser["Browser: /dashboard"]
    Jenkins -->|HTTP + X-API-Key| API
    Jenkins -->|deploy.py| Data
    Jenkins -->|deploy.py --adapter artifact| Art
    Jenkins -.->|deploy.py --adapter iis, PowerShell| IIS
    Jenkins -->|GET /health| Sample
    API --> Data
    Sample --> Data
    Sample --> Art
    Browser -->|HTTP + X-API-Key| API
```

Both services run from the repository root so they share `data/`. Jenkins needs the
credentials `bits-framework-submitter-key` and `bits-framework-approver-key` (secret text).
