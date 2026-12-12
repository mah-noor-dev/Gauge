import React,{useEffect,useMemo,useState} from 'react';
import {ArrowDownToLine,ArrowRight,Layers,Loader2,Scale} from 'lucide-react';
import {api} from '../api';
import {Badge,Empty,Notice,PageHeading} from '../components/common';
import '../styles/scenarios.css';

type Obj=any;
const CesiumMap=React.lazy(()=>import('../MapView'));
function MapView(props:Obj){return <React.Suspense fallback={<div className="map-frame execution-panel" style={{height:props.height||460}}><Loader2 className="spin"/><p>Loading map…</p></div>}><CesiumMap {...props}/></React.Suspense>;}

const PALETTE={'Better':'#19977e','Worse':'#df5d70','New / proposed':'#c58b2a'};
const OUTCOME:Record<string,string>={better:'Better',worse:'Worse',new:'New / proposed'};
const TONE:Record<string,string>={better:'teal',worse:'red',new:'amber',unchanged:'slate'};
const num=(v:number|null|undefined,d=1)=>v==null?'—':new Intl.NumberFormat('en',{maximumFractionDigits:d}).format(v);
const when=(s:string)=>new Date(s).toLocaleString(undefined,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
const signed=(v:number|null|undefined,d=1)=>v==null?'—':(v>0?'+':'')+num(v,d);

export default function ScenarioCompare({project,runs,loads,act,busy,go}:Obj){
 const [scenarioRuns,setScenarioRuns]=useState<Record<string,Obj>>({});
 const [baseId,setBaseId]=useState('');
 const [picked,setPicked]=useState<string[]>([]);
 const [comparison,setComparison]=useState<Obj>(null);
 const [saved,setSaved]=useState<Obj[]>([]);
 const [tab,setTab]=useState(0);
 const [reasons,setReasons]=useState<string[]>([]);
 const [effective,setEffective]=useState<Obj>(null);

 // Label scenario runs with their scenario name and revision number.
 useEffect(()=>{(async()=>{
  const list=await api(`/projects/${project.id}/scenarios`);const out:Record<string,Obj>={};
  for(const s of list){const full=await api('/scenarios/'+s.id);for(const r of full.runs){const rev=full.revisions.find((x:Obj)=>x.id===r.scenario_revision_id);out[r.id]={name:full.name,revision:rev?.revision}; }}
  setScenarioRuns(out);
  setSaved(await api(`/projects/${project.id}/comparisons`));
 })().catch(()=>{});},[project.id,runs.length]);

 const ok=runs.filter((r:Obj)=>r.state==='SUCCEEDED');
 const baselines=ok.filter((r:Obj)=>!r.scenario_revision_id);
 const base=ok.find((r:Obj)=>r.id===baseId);
 const candidates=ok.filter((r:Obj)=>r.scenario_revision_id&&(!base||(r.load_id===base.load_id&&r.baseline_network_id===base.baseline_network_id)));
 const loadName=(id:string)=>{const l=loads.find((x:Obj)=>x.id===id);return l?`${l.name} rev ${l.revision}`:id.slice(0,8);};
 const label=(r:Obj)=>{const s=scenarioRuns[r.id];return s?`${s.name} · rev ${s.revision}`:'Scenario run '+r.id.slice(0,8);};

 const toggle=(id:string)=>setPicked(p=>p.includes(id)?p.filter(x=>x!==id):p.length>=4?p:[...p,id]);
 const compare=()=>act(async()=>{setReasons([]);try{const c=await api(`/projects/${project.id}/comparisons`,{method:'POST',body:JSON.stringify({baseline_run_id:baseId,scenario_run_ids:picked})});setComparison(c);setTab(0);setSaved(await api(`/projects/${project.id}/comparisons`));}catch(e:any){if(e.reasons?.length){setReasons(e.reasons);return;}throw e;}});
 const open=(id:string)=>act(async()=>{setComparison(await api('/comparisons/'+id));setTab(0);setReasons([]);});

 const current=comparison?.result.scenarios[tab];
 useEffect(()=>{const r=current&&ok.find((x:Obj)=>x.id===current.run_id);if(!r){setEffective(null);return;}api('/networks/'+r.network_id).then(setEffective).catch(()=>setEffective(null));},[current?.run_id]);
 const statuses=useMemo(()=>{const out:Record<string,string>={};for(const a of current?.assets||[])if(OUTCOME[a.outcome])out[a.id]=OUTCOME[a.outcome];return out;},[current]);

 return <><PageHeading title="Compare scenarios" subtitle="The same load on the baseline and up to four scenario revisions." actions={comparison&&<a className="secondary" href={`/api/v1/comparisons/${comparison.id}/report`}><ArrowDownToLine size={15}/>Comparison PDF</a>}/>
 <div className="panel">
  <div className="form-grid">
   <label>Baseline run<select value={baseId} onChange={e=>{setBaseId(e.target.value);setPicked([]);setReasons([]);}}><option value="">Choose a completed baseline run</option>{baselines.map((r:Obj)=><option key={r.id} value={r.id}>{loadName(r.load_id)} · {r.summary?.verdict} · {when(r.created_at)}</option>)}</select></label>
   <div><div className="field-label">Scenario runs (same load, up to 4)</div>
    {!base?<p className="muted small">Choose a baseline run first.</p>:candidates.length?<div className="run-checks">{candidates.map((r:Obj)=><label key={r.id} className="check"><input type="checkbox" checked={picked.includes(r.id)} onChange={()=>toggle(r.id)}/>{label(r)} · {num(r.summary?.overflow_volume_m3)} m³ · {when(r.created_at)}</label>)}</div>
    :<p className="muted small">No completed scenario run with this load yet. Run a scenario revision with “{loadName(base.load_id)}”.</p>}
   </div>
  </div>
  <button className="primary" disabled={busy||!base||!picked.length} onClick={compare}><Scale size={15}/>Compare {picked.length||''} scenario{picked.length===1?'':'s'}</button>
  {reasons.length>0&&<Notice tone="warning"><strong>These runs cannot be compared:</strong><ul>{reasons.map(r=><li key={r}>{r}</li>)}</ul></Notice>}
  {!baselines.length&&<Notice>Run a capacity check on the baseline first, then run a scenario with the same load.</Notice>}
 </div>

 {comparison?<>
  <div className="panel"><div className="panel-heading"><h3>Network-wide results</h3><span className="muted small">Load: {comparison.manifest.load_name} rev {comparison.manifest.load_revision} · network v{comparison.manifest.baseline_network_version}</span></div>
   <div className="table-scroll"><table><thead><tr><th/><th>VERDICT</th><th>OVERFLOW VOLUME</th><th>OVERFLOW REDUCED</th><th>OVERFLOW POINTS</th><th>PEAK DEPTH</th><th>ASSETS BETTER / WORSE</th><th>COST</th></tr></thead><tbody>
    <tr className="baseline-row"><td>Baseline</td><td>{comparison.result.baseline.verdict}</td><td>{num(comparison.result.baseline.overflow_volume_m3)} m³</td><td>—</td><td>{comparison.result.baseline.overflow_point_count}</td><td>{num(comparison.result.baseline.peak_depth_m,2)} m</td><td>—</td><td>—</td></tr>
    {comparison.result.scenarios.map((s:Obj,i:number)=><tr key={s.run_id} className={i===tab?'selected-row':''} onClick={()=>setTab(i)}><td><button className="link" onClick={()=>setTab(i)}>{s.scenario_name} · rev {s.revision}</button></td><td>{s.summary.verdict}</td><td>{num(s.summary.overflow_volume_m3)} m³</td><td className={s.summary.overflow_reduction_m3>0?'good':s.summary.overflow_reduction_m3<0?'bad':''}>{signed(s.summary.overflow_reduction_m3)} m³{s.summary.overflow_reduction_pct!=null?` (${signed(s.summary.overflow_reduction_pct)}%)`:''}</td><td>{s.summary.overflow_point_count} ({signed(s.summary.overflow_points_change,0)})</td><td>{num(s.summary.peak_depth_m,2)} m</td><td>{s.asset_counts.better} / {s.asset_counts.worse}</td><td>{s.cost.available?`${s.cost.currency} ${num(s.cost.total,0)}`:'Unavailable'}</td></tr>)}
   </tbody></table></div>
  </div>
  {current&&<div className="compare-detail">
   <div><MapView boundary={project.boundary} network={effective?.geojson} statuses={statuses} palette={PALETTE} height="460px"/></div>
   <div className="panel">
    <div className="tabs">{comparison.result.scenarios.map((s:Obj,i:number)=><button key={s.run_id} className={i===tab?'active':''} onClick={()=>setTab(i)}>{s.scenario_name} r{s.revision}</button>)}</div>
    <p className="small">{current.interventions.map((i:Obj)=>i.type_code.replaceAll('_',' ')).join(', ')||'No interventions'}</p>
    <div className="outcome-chips">{Object.entries(current.asset_counts).map(([k,v])=><Badge key={k} tone={TONE[k]}>{k}: {String(v)}</Badge>)}</div>
    {current.asset_counts.worse>0&&current.summary.overflow_reduction_m3>0&&<Notice tone="warning">Total overflow falls, but {current.asset_counts.worse} asset{current.asset_counts.worse===1?' is':'s are'} worse — water may be moving downstream. Check them before choosing this option.</Notice>}
    <div className="table-scroll compare-assets"><table><thead><tr><th>ASSET</th><th>OUTCOME</th><th>STATUS</th><th>OVERFLOW Δ</th><th>DEPTH Δ</th></tr></thead><tbody>{current.assets.filter((a:Obj)=>a.outcome!=='unchanged').map((a:Obj)=><tr key={a.id}><td>{a.id}</td><td><Badge tone={TONE[a.outcome]}>{a.outcome}</Badge></td><td>{a.status.baseline||'—'} → {a.status.scenario}</td><td>{signed(a.overflow_volume_m3.delta)}{a.overflow_volume_m3.delta!=null?' m³':''}</td><td>{signed(a.max_depth_m.delta,3)}{a.max_depth_m.delta!=null?' m':''}</td></tr>)}</tbody></table></div>
    {current.assets.every((a:Obj)=>a.outcome==='unchanged')&&<p className="muted small">No asset changed beyond the tolerances.</p>}
    <p className="small-note">{comparison.result.notes.join(' ')}</p>
   </div>
  </div>}
 </>:<div className="panel"><Empty icon={Layers} title="No comparison open" action={<button className="secondary" onClick={()=>go('interventions')}>Plan a scenario<ArrowRight size={15}/></button>}>Choose a baseline run and scenario runs above, or reopen a saved comparison below.</Empty></div>}

 {saved.length>0&&<div className="panel"><h3>Saved comparisons</h3><div className="table-scroll"><table><thead><tr><th>CREATED</th><th>SCENARIOS</th><th>BASELINE OVERFLOW</th><th/></tr></thead><tbody>{saved.map((c:Obj)=><tr key={c.id}><td>{when(c.created_at)}</td><td>{c.summary.scenarios.map((s:Obj)=>`${s.scenario_name} r${s.revision}`).join(', ')}</td><td>{num(c.summary.baseline.overflow_volume_m3)} m³</td><td><button className="secondary" onClick={()=>open(c.id)}>Open</button></td></tr>)}</tbody></table></div></div>}
 </>;
}
