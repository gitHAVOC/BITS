// Factor sliders with a live preview from the backend's own engine (GET /api/risk/preview).
import { useEffect, useState } from "react";
import { errorText } from "../api";
import { useApp } from "../context";
import type { Breakdown, Factors } from "../types";
import { Contributions, ErrorNote, RiskMeter, TierBadge } from "./ui";

export const FACTOR_HELP: Record<keyof Factors, string> = {
  impact: "How much of the system or how many users the change touches",
  complexity: "How intricate the change is",
  criticality: "How critical the affected component is",
  history: "How often similar changes failed before",
};

export const PRESETS: { label: string; factors: Factors }[] = [
  { label: "LOW sample (20.00)", factors: { impact: 20, complexity: 20, criticality: 20, history: 20 } },
  { label: "MEDIUM sample (52.00)", factors: { impact: 60, complexity: 50, criticality: 50, history: 40 } },
  { label: "HIGH sample (93.00)", factors: { impact: 95, complexity: 90, criticality: 95, history: 90 } },
  { label: "Boundary 70.00", factors: { impact: 92, complexity: 56, criticality: 79, history: 27 } },
  { label: "Boundary 40.00", factors: { impact: 51, complexity: 15, criticality: 55, history: 31 } },
];

export function usePreview(factors: Factors, change_type = "General", change_id?: number): { preview: Breakdown | null; error: string | null } {
  const { api } = useApp();
  const [preview, setPreview] = useState<Breakdown | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(() => {
      api.preview({...factors, change_type, ...(change_id?{change_id}:{})})
        .then((p) => { if (!cancelled) { setPreview(p); setError(null); } })
        .catch((e) => { if (!cancelled) setError(errorText(e)); });
    }, 120);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [api, change_type, change_id, factors.impact, factors.complexity, factors.criticality, factors.history]); // eslint-disable-line
  return { preview, error };
}

export function FactorInputs({ factors, onChange }: { factors: Factors; onChange: (f: Factors) => void }) {
  return (
    <div className="factors">
      {(Object.keys(FACTOR_HELP) as (keyof Factors)[]).map((name) => (
        <div className="factor" key={name}>
          <label htmlFor={`f-${name}`}>
            <span className="factor-name">{name}</span>
            <span className="muted">{FACTOR_HELP[name]}</span>
          </label>
          <div className="factor-controls">
            <input id={`f-${name}`} type="range" min={0} max={100} step={1} value={factors[name]}
                   onChange={(e) => onChange({ ...factors, [name]: Number(e.target.value) })} />
            <input type="number" min={0} max={100} step={1} value={factors[name]} aria-label={`${name} value`}
                   onChange={(e) => {
                     const v = Math.max(0, Math.min(100, Math.round(Number(e.target.value) || 0)));
                     onChange({ ...factors, [name]: v });
                   }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export function PreviewPanel({ preview, error }: { preview: Breakdown | null; error: string | null }) {
  if (error) return <ErrorNote error={error} />;
  if (!preview) return <p className="muted">Calculating...</p>;
  return (
    <div className="preview">
      <div className="score-line">
        <span className="score">{preview.risk_score.toFixed(2)}</span>
        <TierBadge level={preview.risk_level} />
      </div>
      <RiskMeter score={preview.risk_score} thresholds={preview.thresholds} />
      <Contributions breakdown={preview} />
      {preview.policy && (
        <div>
          <h3>Checks this tier requires</h3>
          <ol className="checks">
            {preview.policy.required_checks.map((c) => <li key={c}><code>{c}</code> {preview.policy?.reasons?.[c]}</li>)}
          </ol>
          {preview.policy.manual_approval_required && (
            <p className="muted">HIGH: a manual approval is required before deployment.</p>
          )}
        </div>
      )}
    </div>
  );
}
