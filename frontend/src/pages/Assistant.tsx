import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ArrowRight,Check,Loader2,MessageSquareText,Sparkles,X} from 'lucide-react';
import {api} from '../api';
import {Badge,Empty,Notice,PageHeading} from '../components/common';
import '../styles/scenarios.css';

type Obj=any;
const CesiumMap=React.lazy(()=>import('../MapView'));
function MapView(props:Obj){return <React.Suspense fallback={<div className="map-frame execution-panel" style={{height:props.height||520}}><Loader2 className="spin"/><p>Loading map…</p></div>}><CesiumMap {...props}/></React.Suspense>;}

const PALETTE={'Changed':'#2f6fd6','Proposed':'#c58b2a','Upstream':'#8a6bd1','Downstream':'#0f9fb5'};
const num=(v:number|null|undefined,d=3)=>v==null?'—':new Intl.NumberFormat('en',{maximumFractionDigits:d}).format(v);
const when=(s:string)=>new Date(s).toLocaleString(undefined,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
const label=(s:string)=>s.replace(/_m2$/,' (m²)').replace(/_m$/,' (m)').replaceAll('_',' ');
const EXAMPLES=['Enlarge pipe P1 to 900 mm','Add a relief pipe from J1 to J3','Put a 500 m² storage tank at J2','Add a canal from J1 to the outfall'];

export default function Assistant({project,network,runs,loads,act,busy,notify,go}:Obj){
 const [status,setStatus]=useState<Obj>(null);
 const [scenarios,setScenarios]=useState<Obj[]>([]);
 const [sid,setSid]=useState('');
 const [scenario,setScenario]=useState<Obj>(null);
 const [effective,setEffective]=useState<Obj>(null);
 const [chat,setChat]=useState<Obj[]>([]);
 const [text,setText]=useState('');
 const [pending,setPending]=useState<Obj>(null);
 const [thinking,setThinking]=useState(false);
 const [runId,setRunId]=useState('');
 const [question,setQuestion]=useState('Why does this network flood and where is it worst?');
 const [explanation,setExplanation]=useState<Obj>(null);
 const end=useRef<HTMLDivElement>(null);

 useEffect(()=>{api('/assistant/status').then(setStatus).catch(()=>setStatus({configured:false}));api(`/projects/${project.id}/scenarios`).then(l=>{setScenarios(l);setSid(l[0]?.id||'');}).catch(()=>{});},[project.id]);
 useEffect(()=>{if(!sid){setScenario(null);return;}api('/scenarios/'+sid).then(setScenario).catch(()=>setScenario(null));setChat([]);setPending(null);},[sid]);
 useEffect(()=>{const id=scenario?.latest?.effective_network_id;if(!id)return;api('/networks/'+id).then(setEffective).catch(()=>setEffective(null));},[scenario?.latest?.effective_network_id]);
 useEffect(()=>{end.current?.scrollIntoView({block:'nearest'});},[chat,thinking]);

 const statuses=useMemo(()=>{const out:Record<string,string>={};const p=pending?.preview;if(!p)return out;p.affected.upstream.forEach((id:string)=>out[id]='Upstream');p.affected.downstream.forEach((id:string)=>out[id]='Downstream');p.affected.changed.forEach((id:string)=>out[id]='Changed');return out;},[pending]);

 const send=async(message:string)=>{
  if(!sid||message.trim().length<2)return;
  const history=chat.map(m=>({role:m.role,content:m.text})).slice(-8);
  setChat(c=>[...c,{role:'user',text:message}]);setText('');setPending(null);setThinking(true);
  try{const r=await api(`/scenarios/${sid}/assistant`,{method:'POST',body:JSON.stringify({message,history}),signal:AbortSignal.timeout(60000)});setChat(c=>[...c,{role:'assistant',text:r.message||'',kind:r.kind,data:r}]);if(r.kind==='proposal')setPending(r);}
  catch(e:any){setChat(c=>[...c,{role:'assistant',text:e.message,kind:'error'}]);}
  finally{setThinking(false);}
 };
 const confirm=()=>act(async()=>{const s=await api(`/scenarios/${sid}/interventions`,{method:'POST',body:JSON.stringify({...pending.proposal,expected_revision:scenario.current_revision,origin:'ai'})});setScenario(s);setPending(null);setChat(c=>[...c,{role:'assistant',text:`Confirmed. Applied as revision ${s.current_revision}. Run it from the Scenarios screen to see the simulated effect.`,kind:'confirmed'}]);notify(`AI proposal applied · revision ${s.current_revision}`);});
 const reject=()=>{setPending(null);setChat(c=>[...c,{role:'assistant',text:'Proposal discarded. Nothing was changed.',kind:'rejected'}]);};
 const explain=()=>act(async()=>{setExplanation(null);setExplanation(await api(`/runs/${runId}/explain`,{method:'POST',body:JSON.stringify({question}),signal:AbortSignal.timeout(60000)}));});

 const okRuns=runs.filter((r:Obj)=>r.state==='SUCCEEDED');
 const loadName=(id:string)=>loads.find((l:Obj)=>l.id===id)?.name||id.slice(0,8);
 const stale=pending&&scenario&&pending.based_on_revision!==scenario.current_revision;

 return <><PageHeading title="Your scenario assistant" subtitle="Describe a change in plain words. Review the proposal on the map, then confirm it — nothing changes before you do." actions={<Badge tone={status?.configured?'teal':'amber'}>{status==null?'Checking…':status.configured?`Connected · ${status.model}`:'Not configured'}</Badge>}/>
 {status&&!status.configured&&<Notice tone="warning">The AI service is not configured. Add <code>GAUGE_LLM_API_KEY</code> (a Groq key) to the server’s <code>.env</code> and restart the API. Every other feature keeps working.</Notice>}
 {!network?<div className="panel"><Empty icon={Sparkles} title="Accept a network first" action={<button className="primary" onClick={()=>go('import')}>Prepare network<ArrowRight size={15}/></button>}>The assistant works on scenarios of an accepted network.</Empty></div>:<>
 <div className="assistant-layout">
  <div className="scenario-map">
   <MapView boundary={project.boundary} network={effective?.geojson||network.geojson} statuses={statuses} palette={PALETTE} height="560px"/>
  </div>
  <aside className="panel assistant-chat">
   <div className="panel-heading"><h3><Sparkles size={16}/>Gauge assistant</h3>
    <select value={sid} onChange={e=>setSid(e.target.value)} aria-label="Scenario">{scenarios.length?scenarios.map(s=><option key={s.id} value={s.id}>{s.name} · rev {s.current_revision}</option>):<option value="">No scenario</option>}</select>
   </div>
   {!scenarios.length&&<Notice>Create a scenario on the Scenarios screen first; the assistant proposes changes to it.<button className="secondary" onClick={()=>go('interventions')}>Open Scenarios</button></Notice>}
   <div className="chat-log">
    {!chat.length&&<div className="chat-empty"><MessageSquareText size={20}/><p>Try one of these:</p>{EXAMPLES.map(x=><button key={x} className="suggestion" disabled={!sid||!status?.configured} onClick={()=>send(x)}>“{x}”</button>)}</div>}
    {chat.map((m,i)=><div key={i} className={'chat-msg '+m.role+' '+(m.kind||'')}>
     <p>{m.text}</p>
     {m.kind==='proposal'&&m.data?.proposal&&<div className="proposal-card">
      <strong>{label(m.data.proposal.type_code)}</strong>
      <dl>{Object.entries(m.data.proposal.targets).map(([k,v])=><div key={k}><dt>{label(k)}</dt><dd>{String(v)}</dd></div>)}{Object.entries(m.data.proposal.params).map(([k,v])=><div key={k}><dt>{label(k)}</dt><dd>{num(v as number)}{m.data.defaulted.includes(k)&&<Badge tone="amber">default</Badge>}</dd></div>)}</dl>
      <p className="small-note">{m.data.preview.affected.upstream.length} upstream · {m.data.preview.affected.downstream.length} downstream assets connected · cost {m.data.preview.cost.available?`${m.data.preview.cost.currency} ${num(m.data.preview.cost.total,0)}`:'Unavailable'}</p>
     </div>}
    </div>)}
    {thinking&&<div className="chat-msg assistant"><p><Loader2 size={14} className="spin"/> Thinking…</p></div>}
    <div ref={end}/>
   </div>
   {pending&&<div className="confirm-bar">
    {stale?<Notice tone="warning">The scenario changed since this proposal. Ask again.</Notice>:<p>Apply this proposal as revision {scenario?.current_revision+1}?</p>}
    <div className="row"><button className="secondary" onClick={reject}><X size={15}/>Discard</button><button className="primary" disabled={busy||stale} onClick={confirm}><Check size={15}/>Confirm & apply</button></div>
   </div>}
   <form className="assistant-compose" onSubmit={e=>{e.preventDefault();send(text);}}>
    <textarea rows={2} maxLength={1000} placeholder={status?.configured?'e.g. Enlarge pipe P1 to 900 mm':'AI service not configured'} disabled={!sid||!status?.configured||thinking} value={text} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send(text);}}}/>
    <button className="primary" disabled={!sid||!status?.configured||thinking||text.trim().length<2}><ArrowRight size={17}/></button>
   </form>
   <p className="small-note">The assistant only fills permitted catalogue actions. All numbers come from the simulation, never from the AI.</p>
  </aside>
 </div>
 <div className="panel">
  <div className="panel-heading"><h3>Explain a result</h3><span className="muted small">Answers use only the stored values of the chosen run.</span></div>
  <div className="form-grid">
   <label>Run<select value={runId} onChange={e=>{setRunId(e.target.value);setExplanation(null);}}><option value="">Choose a completed run</option>{okRuns.map((r:Obj)=><option key={r.id} value={r.id}>{r.scenario_revision_id?'Scenario':'Baseline'} · {loadName(r.load_id)} · {r.summary?.verdict} · {when(r.created_at)}</option>)}</select></label>
   <label>Question<input maxLength={1000} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
  </div>
  <button className="primary" disabled={busy||!runId||!status?.configured||question.trim().length<2} onClick={explain}>{busy?<Loader2 size={15} className="spin"/>:<Sparkles size={15}/>}Explain</button>
  {explanation&&<div className="explanation">
   <p>{explanation.answer}</p>
   <div className="row"><Badge tone={explanation.source==='ai'?'teal':'amber'}>{explanation.source==='ai'?'AI answer · numbers checked against the run':'Shown from stored values (AI answer contained an unverified number)'}</Badge><span className="small-note">Run {explanation.run_id.slice(0,8)} · {explanation.note}</span></div>
  </div>}
 </div></>}
 </>;
}
