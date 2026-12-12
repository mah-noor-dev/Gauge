import React,{useCallback,useEffect,useMemo,useState} from 'react';
import {ArrowRight,CheckCircle2,Eye,Layers,Loader2,Play,Plus,SlidersHorizontal,Trash2} from 'lucide-react';
import {api} from '../api';
import {Badge,Empty,Notice,PageHeading} from '../components/common';
import '../styles/scenarios.css';

type Obj=any;
const CesiumMap=React.lazy(()=>import('../MapView'));
function MapView(props:Obj){return <React.Suspense fallback={<div className="map-frame execution-panel" style={{height:props.height||520}}><Loader2 className="spin"/><p>Loading map…</p></div>}><CesiumMap {...props}/></React.Suspense>;}

const PALETTE={'Changed':'#2f6fd6','Proposed':'#c58b2a','Upstream':'#8a6bd1','Downstream':'#0f9fb5'};
const TYPE_HELP:Record<string,string>={
 pipe_enlarge:'Replace a pipe with a larger diameter.',
 new_pipe:'Add a relief pipe between two existing nodes. It must run downhill.',
 storage_tank:'Turn a junction into a storage tank with a plan area and depth.',
 permeable_surface:'Treat part of a catchment’s impervious area as permeable.',
 partial_blockage:'Test the effect of a partly blocked pipe (a condition, not a measure).'};
const NODE_KINDS=['junction','storage','outfall'];
const num=(v:number|null|undefined,d=2)=>v==null?'—':new Intl.NumberFormat('en',{maximumFractionDigits:d}).format(v);
const when=(s:string)=>new Date(s).toLocaleString(undefined,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
const typeLabel=(code:string)=>code.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());

function costText(c:Obj){
 if(!c||c.cost_basis==='not_applicable')return 'Not applicable';
 if(!c.available)return `Unavailable · ${num(c.quantity)} ${c.unit}`;
 return `${c.currency} ${num(c.total,0)} · ${num(c.quantity)} ${c.unit}`;
}

// Database JSON does not keep key order, so name the target fields explicitly.
function targetSummary(t:Obj){return t.from_node?`${t.from_node} → ${t.to_node}${t.new_link_id?` (new ${t.new_link_id})`:''}`:(t.link_id||t.node_id||t.catchment_id);}
const fieldLabel=(f:string)=>f.replace(/_m2$/,' (m²)').replace(/_m$/,' (m)').replace(/_pct$/,' (%)').replaceAll('_',' ');

export default function Scenarios({project,network,loads,act,busy,notify,go,refresh}:Obj){
 const [catalogue,setCatalogue]=useState<Obj>(null);
 const [scenarios,setScenarios]=useState<Obj[]>([]);
 const [sid,setSid]=useState('');
 const [scenario,setScenario]=useState<Obj>(null);
 const [effective,setEffective]=useState<Obj>(null);
 const [newName,setNewName]=useState('');
 const [code,setCode]=useState('pipe_enlarge');
 const [targets,setTargets]=useState<Obj>({});
 const [params,setParams]=useState<Obj>({});
 const [preview,setPreview]=useState<Obj>(null);
 const [loadId,setLoadId]=useState('');
 const item=catalogue?.items.find((i:Obj)=>i.type_code===code);

 const reload=useCallback(async(keep?:string)=>{
  const list=await api(`/projects/${project.id}/scenarios`);setScenarios(list);
  const next=keep??(list.find((s:Obj)=>s.id===sid)?sid:list[0]?.id||'');setSid(next);
  return next;
 },[project.id,sid]);

 useEffect(()=>{api('/catalogue/current').then(setCatalogue).catch(()=>setCatalogue(false));reload().catch(()=>{});},[project.id]);
 useEffect(()=>{if(!sid){setScenario(null);setEffective(null);return;}api('/scenarios/'+sid).then(setScenario).catch(()=>setScenario(null));},[sid,scenarios]);
 useEffect(()=>{const id=scenario?.latest?.effective_network_id;if(!id){setEffective(null);return;}api('/networks/'+id).then(setEffective).catch(()=>setEffective(null));},[scenario?.latest?.effective_network_id]);
 // Reset the form to catalogue defaults when the type changes.
 useEffect(()=>{if(!item)return;setParams(Object.fromEntries(item.parameters.map((p:Obj)=>[p.name,p.default])));setTargets({});setPreview(null);},[code,!!item]);
 // Keep running scenario states fresh while runs are pending.
 useEffect(()=>{if(!scenario?.runs?.some((r:Obj)=>['QUEUED','RUNNING','CANCELLING'].includes(r.state)))return;const t=setInterval(()=>api('/scenarios/'+scenario.id).then(setScenario).catch(()=>{}),2500);return()=>clearInterval(t);},[scenario]);

 const features:Obj[]=(effective?.geojson||network?.geojson)?.features||[];
 const ofKind=(kinds:string[])=>features.filter(f=>kinds.includes(f.properties.kind)).map(f=>f.properties.id).sort();
 const baselineLoads=loads.filter((l:Obj)=>l.network_id===scenario?.baseline_network_id);

 const statuses=useMemo(()=>{
  const out:Record<string,string>={};
  if(preview?.ok){preview.affected.upstream.forEach((id:string)=>out[id]='Upstream');preview.affected.downstream.forEach((id:string)=>out[id]='Downstream');preview.affected.changed.forEach((id:string)=>out[id]='Changed');}
  else for(const f of features){if(f.properties.source_label==='Proposed')out[f.properties.id]='Proposed';else if(f.properties.scenario_change)out[f.properties.id]='Changed';}
  return out;
 },[preview,features]);

 const onMapSelect=(f:Obj)=>{
  if(!item||!f)return;const p=f.properties;setPreview(null);
  if(item.target_kind==='pipe'&&p.kind==='pipe')setTargets({link_id:p.id});
  else if(item.target_kind==='junction'&&p.kind==='junction')setTargets({node_id:p.id});
  else if(item.target_kind==='catchment'&&p.kind==='catchment')setTargets({catchment_id:p.id});
  else if(item.target_kind==='node_pair'&&NODE_KINDS.includes(p.kind))setTargets((t:Obj)=>!t.from_node||t.to_node?{from_node:p.id}:{...t,to_node:p.id});
 };

 const draft=()=>({type_code:code,targets,params:Object.fromEntries(Object.entries(params).map(([k,v])=>[k,Number(v)]))});
 const runPreview=()=>act(async()=>setPreview(await api(`/scenarios/${sid}/interventions/preview`,{method:'POST',body:JSON.stringify(draft())})));
 const apply=()=>act(async()=>{const s=await api(`/scenarios/${sid}/interventions`,{method:'POST',body:JSON.stringify({...draft(),expected_revision:scenario.current_revision})});setScenario(s);setPreview(null);setTargets({});await reload(sid);notify(`Intervention applied · revision ${s.current_revision}`);});
 const remove=(index:number)=>{if(!window.confirm(`Remove intervention ${index+1}? This creates a new revision; earlier revisions are kept.`))return;act(async()=>{const s=await api(`/scenarios/${sid}/interventions/${index}?expected_revision=${scenario.current_revision}`,{method:'DELETE'});setScenario(s);setPreview(null);await reload(sid);notify(`Intervention removed · revision ${s.current_revision}`);});};
 const create=()=>act(async()=>{const s=await api(`/projects/${project.id}/scenarios`,{method:'POST',body:JSON.stringify({name:newName.trim(),baseline_network_id:network.id})});setNewName('');await reload(s.id);notify('Scenario created from the accepted baseline');});
 const removeScenario=()=>{if(!window.confirm(`Delete scenario “${scenario.name}”? It disappears from your lists; the baseline network is not affected.`))return;act(async()=>{await api('/scenarios/'+sid,{method:'DELETE'});setSid('');await reload('');notify('Scenario deleted');});};
 const runScenario=()=>act(async()=>{await api(`/projects/${project.id}/runs`,{method:'POST',body:JSON.stringify({network_id:scenario.baseline_network_id,load_id:loadId,scenario_revision_id:scenario.latest.id})});setScenario(await api('/scenarios/'+sid));await refresh?.();notify('Scenario run queued');});

 if(!network)return <><PageHeading title="Scenarios & interventions" subtitle="Plan changes on a copy of your accepted network."/><div className="panel"><Empty icon={SlidersHorizontal} title="Accept a network first" action={<button className="primary" onClick={()=>go('import')}>Prepare network<ArrowRight size={15}/></button>}>Scenarios always start from an accepted baseline, which stays unchanged.</Empty></div></>;
 if(catalogue===false)return <><PageHeading title="Scenarios & interventions" subtitle="Plan changes on a copy of your accepted network."/><Notice tone="warning">The intervention catalogue is not available. Restart the API so it can seed catalogue v1.</Notice></>;

 const ready=item&&(item.target_kind==='node_pair'?targets.from_node&&targets.to_node:Object.keys(targets).length>0);
 const latest=scenario?.latest;
 return <><PageHeading title="Scenarios & interventions" subtitle="Each change creates a new revision. The accepted baseline is never modified." actions={scenario&&<Badge tone="teal">Revision {scenario.current_revision}</Badge>}/>
 <div className="scenario-layout">
  <aside className="panel scenario-list">
   <h3>Scenarios</h3>
   <div className="new-scenario"><input placeholder="New scenario name" value={newName} maxLength={120} onChange={e=>setNewName(e.target.value)}/><button className="primary" disabled={busy||newName.trim().length<2} onClick={create} title={`Start from network v${network.version}`}><Plus size={15}/></button></div>
   <p className="small-note">New scenarios start from network v{network.version}.</p>
   {scenarios.length?scenarios.map(s=><button key={s.id} className={'scenario-item '+(s.id===sid?'selected':'')} onClick={()=>{setSid(s.id);setPreview(null);}}><strong>{s.name}</strong><span>rev {s.current_revision} · {s.latest.interventions.length} change{s.latest.interventions.length===1?'':'s'}</span></button>):<p className="muted small">No scenarios yet.</p>}
  </aside>

  <div className="scenario-map">
   {scenario?<MapView boundary={project.boundary} network={effective?.geojson||network.geojson} statuses={statuses} palette={PALETTE} onSelect={onMapSelect} selectedId={targets.link_id||targets.node_id||targets.catchment_id||targets.to_node||targets.from_node} height="520px"/>:
   <div className="panel"><Empty icon={Layers} title="Create or choose a scenario">Name a scenario on the left. It starts as an exact copy of the accepted network.</Empty></div>}
   {scenario&&<div className="panel">
    <div className="panel-heading"><h3>Interventions in revision {scenario.current_revision}</h3><span className="muted small">Total cost: {latest.total_cost.available?`${latest.total_cost.currency} ${num(latest.total_cost.total,0)}`:'Unavailable'}</span></div>
    {latest.interventions.length?<div className="table-scroll"><table><thead><tr><th>#</th><th>TYPE</th><th>TARGET</th><th>PARAMETERS</th><th>COST</th><th/></tr></thead><tbody>{latest.interventions.map((i:Obj,ix:number)=><tr key={ix}><td>{ix+1}</td><td>{typeLabel(i.type_code)}</td><td>{targetSummary(i.targets)}</td><td>{Object.entries(i.params).sort().map(([k,v])=>`${fieldLabel(k)} ${num(v as number,3)}`).join(', ')}</td><td>{costText(i.cost)}</td><td><button className="icon-button" title="Remove (creates a new revision)" disabled={busy} onClick={()=>remove(ix)}><Trash2 size={14}/></button></td></tr>)}</tbody></table></div>:<p className="muted small">No changes yet. This revision runs exactly like the baseline.</p>}
    <div className="scenario-run">
     <label>Load (saved on the baseline)<select value={loadId} onChange={e=>setLoadId(e.target.value)}><option value="">Choose a load</option>{baselineLoads.map((l:Obj)=><option key={l.id} value={l.id}>{l.name} · rev {l.revision}</option>)}</select></label>
     <button className="primary" disabled={busy||!loadId} onClick={runScenario}><Play size={15}/>Run revision {scenario.current_revision}</button>
    </div>
    {!baselineLoads.length&&<Notice>Save a load on the baseline network first (Load scenarios). Comparisons need the same load on baseline and scenario.</Notice>}
    {scenario.runs.length>0&&<div className="table-scroll"><table><thead><tr><th>RUN</th><th>STATE</th><th>VERDICT</th><th>OVERFLOW</th><th>STARTED</th></tr></thead><tbody>{scenario.runs.map((r:Obj)=>{const rev=scenario.revisions?.find((x:Obj)=>x.id===r.scenario_revision_id)?.revision;const load=loads.find((l:Obj)=>l.id===r.load_id);return <tr key={r.id}><td>rev {rev??'?'} · {load?.name||r.load_id.slice(0,8)}</td><td><Badge tone={r.state==='SUCCEEDED'?'teal':r.state==='FAILED'?'red':'amber'}>{r.state}</Badge></td><td>{r.summary?.verdict||'—'}</td><td>{r.summary?num(r.summary.overflow_volume_m3,1)+' m³':'—'}</td><td>{when(r.created_at)}</td></tr>;})}</tbody></table></div>}
    {scenario.runs.some((r:Obj)=>r.state==='SUCCEEDED')&&<button className="secondary" onClick={()=>go('compare')}>Compare with baseline<ArrowRight size={15}/></button>}
    <div className="row between scenario-footer"><span className="small-note">{scenario.revisions?.length} revisions kept · baseline network v{network.version} unchanged</span><button className="danger-button" disabled={busy} onClick={removeScenario}><Trash2 size={14}/>Delete scenario</button></div>
   </div>}
  </div>

  <aside className="panel scenario-form">
   <h3>Add an intervention</h3>
   {!catalogue?<Loader2 className="spin"/>:<>
    <div className="catalogue-list">{catalogue.items.map((i:Obj)=><button key={i.type_code} className={code===i.type_code?'selected':''} onClick={()=>setCode(i.type_code)}><SlidersHorizontal size={14}/>{i.label}</button>)}</div>
    <p className="small-note">{TYPE_HELP[code]}</p>
    {item&&<>
     {item.target_kind==='pipe'&&<label>Pipe<select value={targets.link_id||''} onChange={e=>{setTargets({link_id:e.target.value});setPreview(null);}}><option value="">Click a pipe on the map</option>{ofKind(['pipe']).map(id=><option key={id}>{id}</option>)}</select></label>}
     {item.target_kind==='junction'&&<label>Junction<select value={targets.node_id||''} onChange={e=>{setTargets({node_id:e.target.value});setPreview(null);}}><option value="">Click a junction on the map</option>{ofKind(['junction']).map(id=><option key={id}>{id}</option>)}</select></label>}
     {item.target_kind==='catchment'&&<label>Catchment<select value={targets.catchment_id||''} onChange={e=>{setTargets({catchment_id:e.target.value});setPreview(null);}}><option value="">Choose a catchment</option>{ofKind(['catchment']).map(id=><option key={id}>{id}</option>)}</select></label>}
     {item.target_kind==='node_pair'&&<><label>From node (upstream)<select value={targets.from_node||''} onChange={e=>{setTargets({...targets,from_node:e.target.value});setPreview(null);}}><option value="">Click the first node</option>{ofKind(['junction','storage']).map(id=><option key={id}>{id}</option>)}</select></label><label>To node (downstream)<select value={targets.to_node||''} onChange={e=>{setTargets({...targets,to_node:e.target.value});setPreview(null);}}><option value="">Then click the second node</option>{ofKind(NODE_KINDS).map(id=><option key={id}>{id}</option>)}</select></label></>}
     {item.parameters.map((p:Obj)=><label key={p.name}>{p.label}{p.unit?` (${p.unit})`:''}<input type="number" min={p.min} max={p.max} step={p.step} value={params[p.name]??''} onChange={e=>{setParams({...params,[p.name]:e.target.value});setPreview(null);}}/><span className="hint">Allowed {p.min} – {p.max}{p.unit?' '+p.unit:''}</span></label>)}
     <p className="small-note">Unit cost: {item.cost_available?`${catalogue.currency} ${num(item.unit_cost)} per ${item.cost_unit}`:'Unavailable (no sourced rate)'}</p>
     <button className="secondary full" disabled={busy||!scenario||!ready} onClick={runPreview}><Eye size={15}/>Preview change</button>
     {preview&&!preview.ok&&<Notice tone="warning">{preview.errors.join(' ')}</Notice>}
     {preview?.ok&&<div className="preview-box">
      <strong><CheckCircle2 size={15}/>Valid change</strong>
      <ul>{preview.diff.changed.map((c:Obj,i:number)=><li key={i}>{c.id}: {fieldLabel(c.field)} {typeof c.from==='number'?num(c.from,3):c.from??'—'} → {typeof c.to==='number'?num(c.to,3):c.to}</li>)}{preview.diff.added.map((id:string)=><li key={id}>New pipe {id}</li>)}</ul>
      <p>{preview.affected.upstream.length} upstream · {preview.affected.downstream.length} downstream assets connected (highlighted on the map).</p>
      <p className="small-note">{preview.affected.note}</p>
      <p>Cost: {costText(preview.cost)}</p>
     </div>}
     <button className="primary full" disabled={busy||!preview?.ok} onClick={apply}>{busy?<Loader2 size={15} className="spin"/>:<Plus size={15}/>}Apply as revision {scenario?scenario.current_revision+1:''}</button>
     {!scenario&&<p className="small-note">Create or choose a scenario first.</p>}
    </>}
   </>}
  </aside>
 </div></>;
}
