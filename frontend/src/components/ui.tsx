// Small presentational pieces shared by the pages.
import { useEffect, useRef, type ReactNode } from "react";
import type { Breakdown, Job, Tier } from "../types";

export function TierBadge({ level }: { level: Tier | string }) {
  return <span className={`tier tier-${level}`}>{level}</span>;
}

type Kind = "good" | "bad" | "neutral" | "busy";
const ICON: Record<Kind, ReactNode> = {
  good: <path d="M3 8.5l3 3 7-7" />,
  bad: <path d="M4 4l8 8M12 4l-8 8" />,
  neutral: <path d="M4 8h8" />,
  busy: <circle cx="8" cy="8" r="5" strokeDasharray="20 12" />,
};

export function Status({ kind, children }: { kind: Kind; children: ReactNode }) {
  return (
    <span className={`status status-${kind}`}>
      <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true" fill="none"
           stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        {ICON[kind]}
      </svg>
      {children}
    </span>
  );
}

export function ResultStatus({ value }: { value: string | null | undefined }) {
  if (!value) return <Status kind="neutral">none</Status>;
  if (["PASSED", "SUCCESS", "APPROVED", "succeeded"].includes(value)) return <Status kind="good">{value}</Status>;
  if (["FAILED", "REJECTED", "BLOCKED", "failed"].includes(value)) return <Status kind="bad">{value}</Status>;
  if (["running", "queued"].includes(value)) return <Status kind="busy">{value}</Status>;
  return <Status kind="neutral">{value}</Status>;
}

export function Card({ title, children, actions }: { title?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="card" aria-label={title}>
      {(title || actions) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  return error ? <p className="error" role="alert">{error}</p> : null;
}

/** 0 to 100 scale with the 40 and 70 thresholds marked and the score as a needle. */
export function RiskMeter({ score, thresholds }: { score: number; thresholds: { MEDIUM: number; HIGH: number } }) {
  return (
    <div className="meter" role="img" aria-label={`Risk score ${score.toFixed(2)} on a 0 to 100 scale`}>
      <div className="meter-band low" style={{ width: `${thresholds.MEDIUM}%` }} />
      <div className="meter-band medium" style={{ width: `${thresholds.HIGH - thresholds.MEDIUM}%` }} />
      <div className="meter-band high" style={{ width: `${100 - thresholds.HIGH}%` }} />
      <div className="meter-needle" style={{ left: `${Math.min(100, Math.max(0, score))}%` }} />
      <div className="meter-ticks">
        <span style={{ left: "0%" }}>0</span>
        <span style={{ left: `${thresholds.MEDIUM}%` }}>{thresholds.MEDIUM}</span>
        <span style={{ left: `${thresholds.HIGH}%` }}>{thresholds.HIGH}</span>
        <span style={{ left: "100%" }}>100</span>
      </div>
    </div>
  );
}

export function Contributions({ breakdown }: { breakdown: Breakdown }) {
  const names = Object.keys(breakdown.contributions) as (keyof Breakdown["contributions"])[];
  return (
    <table className="bars">
      <caption className="sr-only">Weighted contribution of each factor</caption>
      <tbody>
        {names.map((name) => (
          <tr key={name}>
            <th scope="row">
              {name} <span className="muted">{breakdown.factors[name]} x {breakdown.weights[name]}</span>
            </th>
            <td>
              <div className="bar" style={{ width: `${(breakdown.contributions[name] / 35) * 100}%` }} />
            </td>
            <td className="num">{breakdown.contributions[name].toFixed(2)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function JobView({ job }: { job: Job | null }) {
  const pre = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (pre.current) pre.current.scrollTop = pre.current.scrollHeight;
  }, [job?.output]);
  if (!job) return null;
  const done = job.status === "succeeded" || job.status === "failed";
  return (
    <div className="job" aria-live="polite">
      <div className="job-head">
        <ResultStatus value={job.status} />
        <span>Job {job.id}: <code>{job.command.slice(0, 2).join(" ")}</code></span>
        {done && (
          <span className="muted">
            exit {job.exit_code}{job.meaning ? `: ${job.meaning}` : ""}
          </span>
        )}
      </div>
      <pre ref={pre} className="log">{job.output || (done ? "(no output)" : "waiting for output...")}</pre>
    </div>
  );
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}
