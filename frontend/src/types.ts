// Shapes returned by the framework API (see docs/API.md).

export type Tier = "LOW" | "MEDIUM" | "HIGH";
export type Role = "submitter" | "approver" | "admin";

export interface Factors {
  impact: number;
  complexity: number;
  criticality: number;
  history: number;
}

export interface Policy {
  revision?: number;
  reasons?: Record<string,string>;
  risk_level: Tier;
  required_checks: string[];
  manual_approval_required: boolean;
}

export interface Breakdown {
  factors: Factors;
  weights: Record<keyof Factors, number>;
  contributions: Record<keyof Factors, number>;
  risk_score: number;
  risk_level: Tier;
  thresholds: { HIGH: number; MEDIUM: number };
  policy?: Policy;
}

export interface Change extends Factors {
  component?: string;
  change_type?: string;
  environment?: string;
  id: number;
  title: string;
  description: string;
  risk_score: number;
  risk_level: Tier;
  created_at: string;
  gate?: { allowed: boolean; reasons: string[] };
}

export interface ChangePage {
  items: Change[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
}

export interface CreatedChange {
  change_id: number;
  risk_score: number;
  risk_level: Tier;
  policy: Policy;
}

export interface ValidationRow {
  id: number;
  change_id: number;
  check_name: string;
  status: "PASSED" | "FAILED" | "SKIPPED";
  evidence: string | null;
  created_at: string;
  duration_ms: number | null;
  mode: string | null;
  run_id: string | null;
  invalidated_at: string | null;
}

export interface Approval {
  id: number;
  approver: string;
  decision: "APPROVED" | "REJECTED";
  justification: string | null;
  on_behalf_of: string | null;
  key_id: string | null;
  invalidated_at: string | null;
  created_at: string;
}

export interface Gate {
  change_id: number;
  allowed: boolean;
  risk_level: Tier;
  required: string[];
  passed: string[];
  failed: string[];
  missing: string[];
  approval_required: boolean;
  approval: Approval | null;
  reasons: string[];
}

export interface PipelineRun {
  id: number;
  build_status: string;
  approval_status: string;
  deployment_status: string;
  verification_status: string;
  rollback_status: string;
  details: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface AuditEvent {
  id: number;
  event: string;
  details: string | null;
  actor: string | null;
  created_at: string;
}

export type JobKind = "validate" | "deploy" | "rollback" | "verify";

export interface Job {
  id: number;
  kind: JobKind;
  change_id: number | null;
  params: Record<string, unknown>;
  command: string[];
  actor: string;
  status: "queued" | "running" | "succeeded" | "failed";
  exit_code: number | null;
  meaning: string | null;
  output?: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobRequest {
  kind: JobKind;
  change_id?: number;
  mode?: "risk-based" | "conventional";
  inject_failure?: string[];
  version?: string;
  fault?: string | null;
  adapter?: "local" | "artifact";
  force?: boolean;
  reason?: string;
}

export interface Config {
  version: string;
  auth_enabled: boolean;
  jobs_enabled: boolean;
  sample_app_url: string;
  weights: Record<keyof Factors, number>;
  thresholds: { HIGH: number; MEDIUM: number };
  policy: Record<Tier, string[]>;
  check_names: string[];
  validation_statuses: string[];
  fault_modes: string[];
  adapters: string[];
  exit_codes: Record<JobKind, Record<string, string>>;
}

export interface Whoami {
  name: string;
  role: Role;
  key_id: string | null;
  auth_enabled: boolean;
}

export interface TargetStatus {
  url: string;
  reachable: boolean;
  http_status: number | null;
  status: string | null;
  version: string | null;
  deployed_version: string;
  error?: string;
  history: { at: string; action: string; transition: string; result: string }[];
}
