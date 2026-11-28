import {useEffect,useState,lazy,Suspense} from 'react';
import {ArrowDownToLine,ArrowRight,Check,FileText,Globe2,Loader2,Map,ShieldCheck,Upload,X} from 'lucide-react';
import {api} from '../api';
import {Badge,Empty,Notice,PageHeading} from '../components/common';

type Issue={element:string;message:string};
type Draft={id:string;name:string;version:number|null;digest:string;geojson:unknown;validation:{errors:Issue[];warnings:Issue[];counts:Record<string,number>}};
type UploadInfo={artifact_id:string;name:string;size_bytes:number;columns:string[];target_fields:string[];feature_count:number;native_swmm:boolean;flow_units:string|null};
type Job={id:string;name:string;state:string;stage:string;network_id:string|null;error:string|null;config:{bbox:number[]};created_at:string};
type ExtentPreview={boundary:unknown;area_m2:number;current_area_m2:number;repairs:number;network:unknown;validation:{errors:Issue[];warnings:Issue[]};proposal_digest:string};
type Props={project:{id:string;boundary:unknown;area_m2?:number};busy:boolean;caps:{generation_worker_online?:boolean};act:(fn:()=>Promise<void>)=>Promise<void>;onAccepted:(network:Draft)=>Promise<void>;onProjectUpdated:()=>Promise<void>};
const activeStates=['QUEUED','RUNNING','CANCELLING'];
const ReviewMap=lazy(()=>import('../MapView'));

export default function NetworkPreparation({project,busy,caps,act,onAccepted,onProjectUpdated}:Props){
 const [source,setSource]=useState<'import'|'generate'>('import');
 const [upload,setUpload]=useState<UploadInfo|null>(null),[mapping,setMapping]=useState<Record<string,string>>({});
 const [note,setNote]=useState(''),[crs,setCrs]=useState('EPSG:4326'),[schematic,setSchematic]=useState(false);
 const [draft,setDraft]=useState<Draft|null>(null),[ack,setAck]=useState(false);
 const [name,setName]=useState('Estimated drainage network'),[estimated,setEstimated]=useState(false);
 const [jobs,setJobs]=useState<Job[]>([]),[jobError,setJobError]=useState('');
 const [extent,setExtent]=useState<ExtentPreview|null>(null),[extentAck,setExtentAck]=useState(false);
 useEffect(()=>{setExtent(null);setExtentAck(false);},[draft?.id,draft?.digest]);
 useEffect(()=>{
  let stopped=false;
  const refresh=()=>api(`/projects/${project.id}/generation`).then((rows:Job[])=>{if(!stopped){setJobs(rows);setJobError('');}}).catch((e:Error)=>{if(!stopped)setJobError(e.message);});
  refresh();const timer=setInterval(refresh,3000);
  return()=>{stopped=true;clearInterval(timer);};
 },[project.id]);
 const active=jobs.some(j=>activeStates.includes(j.state));
 const clearDraft=()=>{setDraft(null);setAck(false);};
 const pick=(file:File)=>act(async()=>{
  if(file.size>50*1024*1024)throw new Error('Maximum network upload size is 50 MB.');
  const data=new FormData();data.append('file',file);
  const result:UploadInfo=await api(`/projects/${project.id}/uploads`,{method:'POST',body:data});
  setUpload(result);setMapping(Object.fromEntries(result.target_fields.filter(f=>result.columns.includes(f)).map(f=>[f,f])));
  setCrs('EPSG:4326');setSchematic(false);clearDraft();
 });
 const validate=()=>act(async()=>{
  const result:Draft=await api(`/projects/${project.id}/networks/validate`,{method:'POST',body:JSON.stringify({artifact_id:upload!.artifact_id,field_mapping:mapping,source_crs:crs,coordinate_mode:schematic?'schematic_fit':'source_crs',dimension_unit:'m',source_note:note})});
  setDraft(result);setAck(false);
 });
 const accept=()=>act(async()=>{
  const result:Draft=await api(`/networks/${draft!.id}/accept`,{method:'POST',body:JSON.stringify({digest:draft!.digest,acknowledge_warnings:ack})});
  await onAccepted(result);
 });
 const generate=()=>act(async()=>{
  await api(`/projects/${project.id}/generation`,{method:'POST',body:JSON.stringify({name,acknowledge_estimated:estimated})});
  setJobs(await api(`/projects/${project.id}/generation`));clearDraft();
 });
 if(!project.boundary)return <><PageHeading title="Prepare your drainage network" subtitle="Save a study area in the map workspace to begin."/><div className="panel"><Empty icon={Map} title="Study area required">Your saved area is used to check imported and generated assets.</Empty></div></>;
 return <>
  <PageHeading title="Prepare your drainage network" subtitle="Generate an estimated network from open data, or import an existing model."/>
  <div className="tabs source-tabs" aria-label="Network source">
   <button className={source==='import'?'active':''} onClick={()=>{setSource('import');clearDraft();}}><Upload size={16}/>Import existing data</button>
   <button className={source==='generate'?'active':''} onClick={()=>{setSource('generate');clearDraft();}}><Globe2 size={16}/>Generate estimated network</button>
  </div>
  <div className="import-grid"><div>
  {source==='generate'?<>
   <div className="panel">
    <h2>Estimate a drainage network</h2>
    <p>Use open roads, elevation and building data for your selected area. Generated pipe locations, sizes and levels remain estimates.</p>
    <label>Network name<input maxLength={150} value={name} onChange={e=>setName(e.target.value)}/></label>
    <Notice>SWMManywhere generates a hypothetical drainage model. Review the data coverage, model extent and outfalls before accepting it. It does not establish the actual underground network.</Notice>
    <label className="check-label"><input type="checkbox" checked={estimated} onChange={e=>setEstimated(e.target.checked)}/>I understand that the generated infrastructure and hydraulic parameters are estimated.</label>
    <div className="row between"><Badge tone={caps.generation_worker_online?'teal':'amber'}>{caps.generation_worker_online?'Generation service online':'Generation service unavailable'}</Badge><button className="primary" disabled={busy||active||!estimated||name.trim().length<2||!caps.generation_worker_online} onClick={generate}><Globe2 size={16}/>Generate network</button></div>
    <p className="small-note">The saved area's bounding rectangle is the generation extent, up to 5 km². Jobs continue when you leave this screen. Data downloads may take several minutes.</p>
   </div>
   <div className="panel"><h3>Generation history</h3>
    {jobError&&<Notice tone="warning">{jobError}</Notice>}
    {!jobs.length?<Empty icon={Globe2} title="No generated models yet">Start a generation job for this study area.</Empty>:jobs.map(job=><div className="generation-job" key={job.id}>
     <div className="row between"><strong>{job.name}</strong><Badge tone={job.state==='FAILED'?'red':job.state==='SUCCEEDED'?'teal':'amber'}>{job.state.replaceAll('_',' ')}</Badge></div>
     <p role="status">{activeStates.includes(job.state)&&<Loader2 size={14} className="spin"/>} {job.stage}</p>
     <small className="muted">{new Date(job.created_at).toLocaleString()}</small>
     {job.error&&<Notice tone="warning">{job.error}</Notice>}
     <div className="panel-actions">{job.network_id&&<button className="primary" disabled={busy} onClick={()=>act(async()=>{setDraft(await api(`/networks/${job.network_id}`));setAck(false);})}><ShieldCheck size={15}/>Review generated model</button>}
      {['QUEUED','RUNNING'].includes(job.state)&&<button className="secondary" disabled={busy} onClick={()=>act(async()=>{await api(`/projects/${project.id}/generation/${job.id}/cancel`,{method:'POST'});setJobs(await api(`/projects/${project.id}/generation`));})}><X size={15}/>Cancel job</button>}</div>
    </div>)}
   </div>
  </>:!upload?<div className="panel upload-panel">
    <label className="dropzone" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();const file=e.dataTransfer.files[0];if(file)pick(file);}}>
     <span className="upload-symbol"><Upload size={30}/></span><h2>Bring your drainage data</h2><p>Drop a SWMM .inp, GeoJSON or CSV file here.</p><span className="primary">Choose file<ArrowRight size={15}/></span><small>Up to 50 MB · SWMM hydraulic units are read from the file</small>
     <input type="file" accept=".inp,.geojson,.json,.csv" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)pick(file);}}/>
    </label>
    <Notice>SWMM models retain their original hydraulic parameters. Referenced external files and unsupported objects produce a clear error.</Notice>
    <p><a className="download-link" href="/examples/reference_network.geojson" download><ArrowDownToLine size={15}/>GeoJSON reference input</a><a className="download-link" href="/examples/study_area.geojson" download><ArrowDownToLine size={15}/>Matching reference boundary</a></p>
   </div>:<div className="panel">
    <div className="panel-heading"><div className="row"><FileText size={22}/><div><h3>{upload.name}</h3><p>{(upload.size_bytes/1024).toFixed(1)} KB · {upload.feature_count} assets</p></div></div><button className="secondary" onClick={()=>{setUpload(null);clearDraft();}}>Another file</button></div>
    {upload.native_swmm?<>
     <Notice>Source flow units: {upload.flow_units}. Hydraulic dimensions and results are converted to SI without replacing the source model parameters.</Notice>
     <label className="check-label"><input type="checkbox" checked={schematic} onChange={e=>{setSchematic(e.target.checked);clearDraft();}}/>Place local schematic coordinates inside my study area for visualization only.</label>
     {schematic?<Notice tone="warning">This placement is not a surveyed geographical location. Source hydraulic lengths and catchment areas are retained.</Notice>:<label>Actual source coordinate reference system<input value={crs} placeholder="EPSG:32643" pattern="EPSG:[0-9]{4,6}" onChange={e=>{setCrs(e.target.value);clearDraft();}}/><small>Lahore UTM data commonly uses EPSG:32643; verify your file's actual CRS.</small></label>}
    </>:<Notice>GeoJSON/CSV inputs require EPSG:4326 coordinates and metre dimensions.</Notice>}
    <label>Data source and assumptions<textarea rows={3} required value={note} onChange={e=>{setNote(e.target.value);clearDraft();}} placeholder="Provider, survey date, vertical datum and any assumed parameters"/></label>
    {!upload.native_swmm&&<><h3>Field mapping</h3><div className="mapping-table"><div className="mapping-header"><span>GAUGE FIELD</span><span>SOURCE COLUMN</span></div>{upload.target_fields.map(field=><div key={field}><span>{field}</span><select aria-label={'Map '+field} value={mapping[field]||''} onChange={e=>{setMapping({...mapping,[field]:e.target.value});clearDraft();}}><option value="">Not mapped / not applicable</option>{upload.columns.map(column=><option key={column}>{column}</option>)}</select></div>)}</div></>}
    <div className="panel-actions"><button className="primary" disabled={busy||note.trim().length<5||(!schematic&&!/^EPSG:\d{4,6}$/.test(crs))} onClick={validate}><ShieldCheck size={16}/>Validate model</button></div>
   </div>}
  </div><aside className="panel validation-panel">
   <h3>Validation and acceptance</h3>
   {!draft?<Empty icon={ShieldCheck} title="Review before acceptance">Both input routes create a draft. Review its errors, source labels and warnings before saving an immutable version.</Empty>:<>
    <h4>{draft.name}</h4><div className="validation-counts"><div className={draft.validation.errors.length?'red':'green'}><strong>{draft.validation.errors.length}</strong><span>Blocking errors</span></div><div className="amber"><strong>{draft.validation.warnings.length}</strong><span>Warnings</span></div></div>
    {!!(draft.geojson as any)?.gauge_model&&draft.validation.errors.length>0&&<>
     <Notice>The model may extend beyond the selected area. Preview its actual extent and any map-ring repairs before changing the study area. Hydraulic inputs remain unchanged.</Notice>
     <button className="secondary full" disabled={busy} onClick={()=>act(async()=>{setExtent(await api(`/networks/${draft.id}/extent-review`));setExtentAck(false);})}>Review model extent</button>
     {extent&&<div className="extent-review-panel">
      <h4>Proposed study area</h4>
      <p><strong>{(extent.current_area_m2/1e6).toFixed(3)} → {(extent.area_m2/1e6).toFixed(3)} km²</strong></p>
      <p>{extent.repairs} map shapes repaired with their areas preserved. Pipe locations, lengths and hydraulic parameters stay at their source values.</p>
      <Suspense fallback={<p>Loading extent preview…</p>}><ReviewMap boundary={extent.boundary} network={extent.network} editable={false} height="280px"/></Suspense>
      {extent.validation.errors.length>0?<Notice tone="warning">This preview still has {extent.validation.errors.length} blocking errors. {extent.validation.errors[0]?.message}</Notice>:<>
       <label className="check-label"><input type="checkbox" checked={extentAck} onChange={e=>setExtentAck(e.target.checked)}/>I have reviewed the map and agree to extend the study area to cover this model.</label>
       <button className="primary full" disabled={busy||!extentAck} onClick={()=>act(async()=>{
        const result=await api(`/networks/${draft.id}/extent-review`,{method:'POST',body:JSON.stringify({proposal_digest:extent.proposal_digest,acknowledge_extent_change:extentAck})});
        setDraft(result.network);setAck(false);await onProjectUpdated();
       })}>Apply reviewed extent</button>
      </>}
     </div>}
    </>}
    {draft.validation.errors.length>0&&<div className="validation-messages errors">{draft.validation.errors.map((issue,i)=><div key={i}><strong>{issue.element}</strong><p>{issue.message}</p></div>)}</div>}
    <div className="validation-messages">{draft.validation.warnings.map((issue,i)=><div key={i}><strong>{issue.element}</strong><p>{issue.message}</p></div>)}</div>
    <label className="check-label"><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>I have reviewed the source assumptions and validation warnings.</label>
    <button className="primary full" disabled={busy||!ack||draft.validation.errors.length>0} onClick={accept}><Check size={16}/>Accept network version</button>
    <p className="small-note">Accepted baseline versions are immutable. All later simulations reference a saved network and load revision.</p>
   </>}
  </aside></div>
 </>;
}
