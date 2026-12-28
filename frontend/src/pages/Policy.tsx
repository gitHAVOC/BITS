import defaults from "../defaultPolicy.json";
import { useEffect, useState } from "react";
import { useApp } from "../context";
import { Card, ErrorNote, when } from "../components/ui";
import { errorText } from "../api";

type Rules = {weights:Record<string,number>; thresholds:Record<string,number>; rules:Record<string,string[]>};
type Settings = {active: Rules & {revision:number}; defaults:Rules; editable:boolean;
  history:{id:number;config:Rules;created_at:string;actor:string}[]};

export function PolicyPage() {
  const {api,config} = useApp();
  const [settings,setSettings] = useState<Settings>();
  const [draft,setDraft] = useState<Rules>();
  const [error,setError] = useState<string|null>(null);
  const [busy,setBusy] = useState(false);
  const [kind,setKind]=useState('Database');
  const [refresh,setRefresh] = useState(0);
  useEffect(()=>{
    if(!config)return;
    if(config.version.startsWith("1.")){
      setSettings({active:{...defaults,revision:0},defaults,editable:false,history:[]});
      setDraft(defaults);setError(null);return;
    }
    let cancelled=false;
    api.get<Settings>("/api/settings").then(s=>{
      if(cancelled)return;
      const {weights,thresholds,rules}=s.active;
      setSettings(s);setDraft({weights,thresholds,rules});setError(null);
    }).catch(e=>{if(!cancelled)setError(errorText(e))});
    return ()=>{cancelled=true};
  },[api,refresh,config]);
  if(!settings||!draft)return error?<ErrorNote error={error}/>:<p>Loading policy…</p>;
  const total=Object.values(draft.weights).reduce((a,b)=>a+b,0);
  const valid=total===100 && draft.thresholds.MEDIUM>0 && draft.thresholds.HIGH>draft.thresholds.MEDIUM;
  const checks=(config?.check_names??[]).filter(c=>c!=="manual_approval");
  const score = (60*draft.weights.impact + 50*draft.weights.complexity + 50*draft.weights.criticality + 40*draft.weights.history)/100;
  const tier = score>=draft.thresholds.HIGH?"HIGH":score>=draft.thresholds.MEDIUM?"MEDIUM":"LOW";
  const selected = new Set([...(config?.policy[tier]??[]),...(draft.rules[kind]??[])]);
  return <form className="stack" onSubmit={async e=>{
    e.preventDefault();setBusy(true);
    try {await api.post("/api/settings",draft);setRefresh(n=>n+1)}
    catch(err){setError(errorText(err))}finally{setBusy(false)}
  }}>
    <div className="page-head"><h1>Risk policy · Revision {settings.active.revision}</h1>
      <button type="button" onClick={()=>setDraft(settings.defaults)}>Load defaults</button></div>
    {config?.version.startsWith("1.")&&<p role="status">Connected to v1. This preview uses the bundled v2 rules and does not affect the server.</p>}
    <p className="note">{settings.editable?"Publish to apply these rules to new changes.":"Preview only. Publishing requires an authenticated admin."} Existing changes keep their original policy.</p>
    {(["weights","thresholds"] as const).map(group=><Card key={group} title={group==="weights"?"Factor weights · "+total+"%":"Minimum tier scores"}>
      <div className="fields">{Object.entries(draft[group]).map(([key,value])=>
        <label key={key}>{key}<input type="number" min={0} max={100} required value={value}
          onChange={e=>setDraft({...draft,[group]:{...draft[group],[key]:Number(e.target.value)}})}/></label>)}</div>
    </Card>)}
    {!valid&&<p role="alert">Weights must total 100%. Set MEDIUM above zero and HIGH above MEDIUM.</p>}
    <Card title="Additional mandatory checks">
      <p>These rules add to the tier minimum. HIGH always requires approval.</p>
      <div className="scroll"><table className="rule-grid"><thead><tr><th>Change type</th>
        {checks.map(c=><th key={c}>{c.replace(/_/g," ")}</th>)}</tr></thead>
        <tbody>{Object.entries(draft.rules).map(([kind,list])=><tr key={kind}><td>{kind}</td>
          {checks.map(c=><td key={c}><input type="checkbox" aria-label={kind+" "+c} checked={list.includes(c)}
            onChange={e=>setDraft({...draft,rules:{...draft.rules,[kind]:e.target.checked?[...list,c]:list.filter(x=>x!==c)}})}/></td>)}</tr>)}</tbody></table></div>
    </Card>
    {valid&&<Card title="Preview a change">
      <div className="page-head"><label>Example type <select value={kind} onChange={e=>setKind(e.target.value)}>{Object.keys(draft.rules).map(k=><option key={k}>{k}</option>)}</select></label><strong className="metric">{score.toFixed(2)} · {tier}</strong></div>
      <p className="muted">Impact 60 · Complexity 50 · Criticality 50 · History 40</p>
      <p>{[...selected].map(c=>c.replace(/_/g," ")).join(" · ")}</p>
    </Card>}
    <ErrorNote error={error}/>
    {settings.editable&&<button className="primary" disabled={!valid||busy}>Publish policy</button>}
    <Card title="Revision history">{settings.history.length===0&&<p>Using the original policy.</p>}
      {settings.history.map(r=><p key={r.id}>#{r.id} · {when(r.created_at)} · {r.actor} <button type="button" onClick={()=>setDraft(r.config)}>Load revision {r.id}</button></p>)}</Card>
  </form>
}
