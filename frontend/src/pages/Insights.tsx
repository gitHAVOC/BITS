import {useEffect,useState} from "react";
import {useApp} from "../context";
import {Card,ErrorNote,when} from "../components/ui";
import {errorText} from "../api";
import type {PipelineRun} from "../types";

type Pipeline = PipelineRun & {title:string;change_id:number};
type Report = {total_runs:number;experiments:Record<string,{overall:Record<string,number|null>}>};

export function Insights(){
  const {api}=useApp();
  const [data,setData]=useState<{summary:Record<string,unknown>;runs:Pipeline[];evaluation:Report}>();
  const [error,setError]=useState<string|null>(null);
  useEffect(()=>{
    let stopped=false;
    Promise.all([api.summary(),api.get<Pipeline[]>("/api/reports/pipelines"),api.get<Report>("/api/reports/experiments")])
      .then(([summary,runs,evaluation])=>{if(!stopped)setData({summary,runs,evaluation})})
      .catch(e=>{if(!stopped)setError(errorText(e))});
    return ()=>{stopped=true};
  },[api]);
  if(!data)return error?<ErrorNote error={error}/>:<p>Loading reports…</p>;
  const {summary,runs,evaluation}=data;
  return <div className="stack">
    <div className="page-head"><h1>Pipeline history</h1>
      <a download="validation-report.json" href={"data:application/json;charset=utf-8,"+encodeURIComponent(JSON.stringify(data,null,2))}>Download report</a></div>
    <div className="fields">{Object.entries({Changes:summary.total_changes,"Recent pipelines":runs.length,"Experiment runs":evaluation.total_runs}).map(([k,v])=>
      <Card key={k}><span className="muted">{k}</span><strong className="metric">{String(v)}</strong></Card>)}</div>
    <Card title="Latest 100 pipeline runs">
      {!runs.length?<p>No pipelines recorded. Console jobs are listed under Target &amp; jobs.</p>:
      <div className="scroll"><table><thead><tr>{["Change","Recorded","Build","Approval","Deployment","Verification","Rollback","Duration","Evidence"].map(h=><th key={h}>{h}</th>)}</tr></thead>
      <tbody>{runs.map(r=><tr key={r.id}><td><a href={"#/changes/"+r.change_id}>{r.title}</a></td><td>{when(r.created_at)}</td>
        <td>{r.build_status}</td><td>{r.approval_status}</td><td>{r.deployment_status}</td><td>{r.verification_status}</td>
        <td>{r.rollback_status}</td><td>{r.duration_ms??"—"} ms</td><td>{r.details}</td></tr>)}</tbody></table></div>}
    </Card>
    <Card title="Experimental evaluation">
      {!evaluation.total_runs&&<p>No experiments in this database.</p>}
      {Object.entries(evaluation.experiments).map(([k,v])=><details key={k}><summary>{k} · {v.overall.runs} runs</summary>
        <dl className="facts">{Object.entries(v.overall).map(([name,value])=><div key={name}><dt>{name.replace(/_/g," ")}</dt><dd>{value??"—"}</dd></div>)}</dl></details>)}
      <p><a href="https://github.com/gitHAVOC/BITS/tree/main/results" target="_blank" rel="noreferrer">Benchmark results on GitHub ↗</a></p>
    </Card>
  </div>
}
