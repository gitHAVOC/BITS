import study from "../study.json";
import {useEffect,useState} from "react";
import {useApp} from "../context";
import {Card,ErrorNote,when} from "../components/ui";
import {errorText} from "../api";
import type {PipelineRun} from "../types";

type Pipeline = PipelineRun & {title:string;change_id:number};
type Report = {total_runs:number;experiments:Record<string,{overall:Record<string,number|null>}>};

export function Insights(){
  const {api,config}=useApp();
  const [data,setData]=useState<{summary:Record<string,unknown>;runs:Pipeline[];evaluation:Report}>();
  const [error,setError]=useState<string|null>(null);
  useEffect(()=>{
    if(!config)return;
    let stopped=false;
    Promise.all([api.summary(),config.version.startsWith("1.")?Promise.resolve<Pipeline[]>([]):api.get<Pipeline[]>("/api/reports/pipelines"),api.get<Report>("/api/reports/experiments")])
      .then(([summary,runs,evaluation])=>{if(!stopped)setData({summary,runs,evaluation})})
      .catch(e=>{if(!stopped)setError(errorText(e))});
    return ()=>{stopped=true};
  },[api,config]);
  if(!data)return error?<ErrorNote error={error}/>:<p>Loading reports…</p>;
  const {summary,runs,evaluation}=data;
  return <div className="stack">
    <div className="page-head"><h1>Pipeline history</h1>
      <a download="validation-report.json" href={"data:application/json;charset=utf-8,"+encodeURIComponent(JSON.stringify({...data,study},null,2))}>Download report</a></div>
    <div className="fields">{Object.entries({Changes:summary.total_changes,"Recent pipelines":runs.length,"Experiment runs":evaluation.total_runs}).map(([k,v])=>
      <Card key={k}><span className="muted">{k}</span><strong className="metric">{String(v)}</strong></Card>)}</div>
    <Card title="Local Jenkins demonstration">
      <p>Archived staging runs · <a href="https://github.com/gitHAVOC/BITS/blob/3458a382252cb8d13ce031c79b878813a42b2ba3/docs/jenkins/build-3.json">Build 3 passed</a> · <a href="https://github.com/gitHAVOC/BITS/blob/3458a382252cb8d13ce031c79b878813a42b2ba3/docs/jenkins/build-4.json">Build 4 rolled back after a simulated crash</a></p>
    </Card>
    <Card title="Latest 100 pipeline runs">
      {config?.version.startsWith("1.")?<p>Connected to v1. Open an individual change to view its pipeline records.</p>:!runs.length?<p>No pipelines recorded. Console jobs are listed under Target &amp; jobs.</p>:
      <div className="scroll"><table><thead><tr>{["Change","Recorded","Build","Approval","Deployment","Verification","Rollback","Duration","Evidence"].map(h=><th key={h}>{h}</th>)}</tr></thead>
      <tbody>{runs.map(r=><tr key={r.id}><td><a href={"#/changes/"+r.change_id}>{r.title}</a></td><td>{when(r.created_at)}</td>
        <td>{r.build_status}</td><td>{r.approval_status}</td><td>{r.deployment_status}</td><td>{r.verification_status}</td>
        <td>{r.rollback_status}</td><td>{r.duration_ms??"—"} ms</td><td>{r.details}</td></tr>)}</tbody></table></div>}
    </Card>
    <Card title="Controlled study · 21 changes, 63 runs">
      <p className="muted">Recorded sample application benchmark · seed {study.seed}. These results are independent of the connected database.</p>
      <div className="scroll"><table>
        <thead><tr>{["Strategy","Checks","Coverage","Unnecessary","Defects caught","Failed runs blocked","Detection time","Overhead","Rollbacks","Unhealthy"].map(h=><th key={h}>{h}</th>)}</tr></thead>
        <tbody>{study.results.map(r=><tr key={r.strategy}>
          <td>{r.strategy==="A"?"Fixed checklist":r.strategy==="B"?"Risk-based":"Risk + verification"}</td>
          <td>{r.checks}</td><td>{r.coverage}%</td><td>{r.unnecessary}%</td>
          <td>{r.detected}/{r.injected}</td><td>{r.blocked}/{r.failed}</td>
          <td>{r.detection===null?"—":r.detection+" ms"}</td><td>{r.overhead} ms</td>
          <td>{r.rollbacks}</td><td>{r.unhealthy}</td></tr>)}</tbody>
      </table></div>
      <p>Equal weights changed the tier of {study.reclassified} of {study.scenarios} scenarios.</p>
      <a href="https://github.com/gitHAVOC/BITS/tree/3458a382252cb8d13ce031c79b878813a42b2ba3/results/v2-s42" target="_blank" rel="noreferrer">Study data and method ↗</a>
    </Card>
    <Card title="Connected experiments">
      {!evaluation.total_runs&&<p>No experiments in this database.</p>}
      {Object.entries(evaluation.experiments).map(([k,v])=><details key={k}><summary>{k} · {v.overall.runs} runs</summary>
        <dl className="facts">{Object.entries(v.overall).map(([name,value])=><div key={name}><dt>{name.replace(/_/g," ")}</dt><dd>{value??"—"}</dd></div>)}</dl></details>)}
      <p><a href="https://github.com/gitHAVOC/BITS/tree/3458a382252cb8d13ce031c79b878813a42b2ba3/results" target="_blank" rel="noreferrer">Benchmark results on GitHub ↗</a></p>
    </Card>
  </div>
}
