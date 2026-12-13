import hashlib
import io
import json
import os
import re
import secrets
import smtplib
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Request, Response, UploadFile, File
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, func, text, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from geoalchemy2.shape import from_shape
from shapely.geometry import shape, MultiPolygon
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from . import assistant as ai_service
from .models import User, AuthSession, ResetToken, Project, Network, Node, Link, Catchment, Load, Run, GenerationJob, Artifact, Audit, Scenario, ScenarioRevision, SessionLocal, get_db, now, uid
from . import domain

STORE = Path(os.getenv('GAUGE_DATA_DIR', './data')).resolve()
STORE.mkdir(parents=True, exist_ok=True)
PASSWORDS = PasswordHasher()
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(30))
COOKIE_SECURE = os.getenv('COOKIE_SECURE','false').lower() == 'true'
WORKER_TOKEN = os.getenv('GAUGE_WORKER_TOKEN','')
VERSION = '0.4.1'

@asynccontextmanager
async def lifespan(app):
    app.state.worker_seen = None
    yield

app = FastAPI(title='Gauge API', version=VERSION, lifespan=lifespan, docs_url='/api/docs', openapi_url='/api/openapi.json')

@app.exception_handler(ValueError)
async def value_error(request, exc):
    return JSONResponse(status_code=422,content={'detail':str(exc)})

@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse(status_code=409,content={'detail':'This record already exists or was changed concurrently. Reload and try again.'})

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid',allow_inf_nan=False)

class Register(Strict):
    name: str = Field(min_length=2,max_length=100)
    email: str = Field(min_length=5,max_length=254)
    password: str = Field(min_length=12,max_length=128)

class SignIn(Strict):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)

class ProjectDraft(Strict):
    name: str = Field(min_length=2,max_length=120)
    description: str = Field(default='',max_length=2000)

class AreaDraft(Strict):
    geometry: dict
    crs: str = 'EPSG:4326'

class ImportDraft(Strict):
    artifact_id: str
    field_mapping: dict[str,str] = Field(default_factory=dict)
    source_crs: str = Field(default='EPSG:4326',pattern=r'^EPSG:\d{4,6}$')
    coordinate_mode: str = Field(default='source_crs',pattern=r'^(source_crs|schematic_fit)$')
    dimension_unit: str = 'm'
    source_note: str = Field(min_length=5,max_length=1000)

class Acceptance(Strict):
    acknowledge_warnings: bool = False
    digest: str

class LoadDraft(Strict):
    name: str = Field(min_length=2,max_length=120)
    network_id: str
    duration_s: float
    rainfall: dict | None = None
    point_inflows: list[dict] = Field(default_factory=list,max_length=50)

class RunDraft(Strict):
    network_id: str
    load_id: str
    scenario_revision_id: str | None = None

def sha(token):
    return hashlib.sha256(token.encode()).hexdigest()

def email(value):
    value = value.strip().lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value):
        raise ValueError('Enter a valid email address.')
    return value

def password(value):
    if len(value) < 12 or not re.search('[A-Za-z]',value) or not re.search('[0-9]',value):
        raise ValueError('Use at least 12 characters with a letter and a number.')
    return PASSWORDS.hash(value)

def user_view(u):
    return {'id':u.id,'name':u.name,'email':u.email,'role':u.role,'active':u.active}

def actor(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get('gauge_session','')
    record = db.scalar(select(AuthSession).where(AuthSession.token_hash == sha(token),AuthSession.expires_at > now())) if token else None
    u = db.get(User,record.user_id) if record else None
    if not u or not u.active:
        raise HTTPException(401,'Sign in to continue.')
    if request.method not in ['GET','HEAD','OPTIONS'] and not secrets.compare_digest(record.csrf_hash,sha(request.headers.get('X-CSRF-Token',''))):
        raise HTTPException(403,'Session verification expired. Refresh the page and try again.')
    request.state.session_id = record.id
    return u

def admin(u: User = Depends(actor)):
    if u.role != 'Admin':
        raise HTTPException(403,'Administrator access is required.')
    return u

def owned(db,u,pid):
    p = db.scalar(select(Project).where(Project.id == pid,Project.owner_id == u.id,Project.deleted_at.is_(None)))
    if not p:
        raise HTTPException(404,'Project not found.')
    return p

def network_owned(db,u,nid):
    n = db.get(Network,nid)
    if not n:
        raise HTTPException(404,'Network not found.')
    owned(db,u,n.project_id)
    return n

def audit(db,u,action,pid=None,**details):
    db.add(Audit(actor_id=u.id if u else None,project_id=pid,action=action,details=details))

def project_view(db,p):
    nets = db.scalar(select(func.count(Network.id)).where(Network.project_id == p.id,Network.status == 'ACCEPTED'))
    runs = db.scalar(select(func.count(Run.id)).where(Run.project_id == p.id))
    loads = db.scalar(select(func.count(Load.id)).where(Load.project_id == p.id))
    return {'id':p.id,'name':p.name,'description':p.description,'boundary':p.boundary_json,'area_m2':p.area_m2,'updated_at':p.updated_at.isoformat(),'created_at':p.created_at.isoformat(),'network_count':nets,'run_count':runs,'load_count':loads}

def network_view(n,full=False):
    value = {'id':n.id,'name':n.name,'version':n.version,'status':n.status,'validation':n.validation,'digest':n.digest,'source_note':n.source_note,'created_at':n.created_at.isoformat()}
    if full:
        value['geojson'] = n.payload
    return value

def load_view(l):
    return {'id':l.id,'name':l.name,'revision':l.revision,'network_id':l.network_id,'payload':l.payload,'digest':l.digest,'created_at':l.created_at.isoformat()}

def run_view(r):
    return {'id':r.id,'network_id':r.network_id,'baseline_network_id':r.baseline_version_id,'scenario_revision_id':r.scenario_revision_id,'load_id':r.load_id,'state':r.state,'progress':r.progress,'manifest':r.manifest,'summary':r.summary,'error':r.error,'created_at':r.created_at.isoformat(),'finished_at':r.finished_at.isoformat() if r.finished_at else None}

@app.get('/api/v1/health')
def health(db: Session = Depends(get_db)):
    try:
        version = db.scalar(text('SELECT postgis_lib_version()'))
        return {'status':'ok','database':'PostgreSQL/PostGIS','postgis_version':version,'application_version':VERSION}
    except Exception:
        raise HTTPException(503,'PostgreSQL/PostGIS is unavailable. Check DATABASE_URL and database initialization.')

@app.get('/api/v1/capabilities')
def capabilities():
    seen = getattr(app.state,'worker_seen',None)
    generation_seen = getattr(app.state,'generation_worker_seen',None)
    return {'version':VERSION,'imports':['GeoJSON','CSV','SWMM .inp'],'swmm_worker_online':bool(seen and (now()-seen).total_seconds()<30),'generation_worker_online':bool(generation_seen and (now()-generation_seen).total_seconds()<30),'smtp_configured':bool(os.getenv('SMTP_HOST')),'ai_available':ai_service.available(),'cesium_ion_token':os.getenv('GAUGE_CESIUM_ION_TOKEN',''),'ml_available':False,'estimated_network_available':bool(generation_seen and (now()-generation_seen).total_seconds()<30),'interventions_available':True,'limits':{'area_km2':5,'upload_mb':50,'features':5000,'simulation_h':24},'notices':['Hydraulic outputs are simulated estimates.','Generated infrastructure remains estimated.']}

@app.post('/api/v1/auth/register',status_code=201)
def register(data:Register,db:Session=Depends(get_db)):
    if len(data.name.strip())<2:raise ValueError('Enter a name with at least two non-space characters.')
    address = email(data.email)
    if db.scalar(select(User.id).where(User.email==address)):
        raise HTTPException(409,'This email is registered. Sign in or reset your password.')
    u = User(name=data.name.strip(),email=address,password_hash=password(data.password))
    db.add(u); db.flush(); audit(db,u,'account.registered'); db.commit()
    return user_view(u)

@app.post('/api/v1/auth/login')
def login(data:SignIn,response:Response,db:Session=Depends(get_db)):
    u = db.scalar(select(User).where(User.email==data.email.strip().lower()).with_for_update())
    try:
        valid = PASSWORDS.verify(u.password_hash if u else DUMMY_HASH,data.password)
    except VerifyMismatchError:
        valid = False
    if not u or not u.active or (u.locked_until and u.locked_until>now()) or not valid:
        if u and not (u.locked_until and u.locked_until>now()):
            u.failures += 1
            if u.failures>=5:
                u.locked_until=now()+timedelta(minutes=15)
                u.failures=0
            db.commit()
        raise HTTPException(401,'Incorrect email or password, or the account is temporarily unavailable.')
    u.failures=0; u.locked_until=None
    token,csrf=secrets.token_urlsafe(40),secrets.token_urlsafe(32)
    db.add(AuthSession(user_id=u.id,token_hash=sha(token),csrf_hash=sha(csrf),expires_at=now()+timedelta(hours=8)))
    audit(db,u,'account.signed_in'); db.commit()
    response.set_cookie('gauge_session',token,max_age=28800,httponly=True,secure=COOKIE_SECURE,samesite='lax',path='/')
    return {'user':user_view(u),'csrf_token':csrf}

@app.get('/api/v1/auth/me')
def me(request:Request,u:User=Depends(actor),db:Session=Depends(get_db)):
    csrf=secrets.token_urlsafe(32)
    s=db.get(AuthSession,request.state.session_id);s.csrf_hash=sha(csrf);db.commit()
    return {'user':user_view(u),'csrf_token':csrf}

@app.post('/api/v1/auth/logout')
def logout(request:Request,response:Response,u:User=Depends(actor),db:Session=Depends(get_db)):
    db.execute(delete(AuthSession).where(AuthSession.id==request.state.session_id));db.commit()
    response.delete_cookie('gauge_session',path='/')
    return {'ok':True}

class ResetRequest(Strict):
    email:str=Field(max_length=254)

@app.post('/api/v1/auth/password-reset/request')
def request_reset(data:ResetRequest,db:Session=Depends(get_db)):
    host=os.getenv('SMTP_HOST')
    if not host:
        raise HTTPException(503,'Password-reset email is not configured. Ask the project administrator to configure SMTP.')
    u=db.scalar(select(User).where(User.email==data.email.strip().lower(),User.active.is_(True)))
    if u:
        recent=db.scalar(select(func.count(ResetToken.id)).where(ResetToken.user_id==u.id,ResetToken.created_at>now()-timedelta(minutes=15)))
        if recent<3:
            token=secrets.token_urlsafe(40)
            db.add(ResetToken(user_id=u.id,token_hash=sha(token),expires_at=now()+timedelta(minutes=20)))
            msg=EmailMessage();msg['Subject']='Reset your Gauge password';msg['From']=os.getenv('SMTP_FROM','gauge@localhost');msg['To']=u.email
            origin=os.getenv('PUBLIC_ORIGIN','http://localhost:5173').rstrip('/')
            msg.set_content(f'Use this single-use link within 20 minutes: {origin}/?reset={token}\nIf you did not request it, ignore this message.')
            try:
                with smtplib.SMTP(host,int(os.getenv('SMTP_PORT','587')),timeout=15) as smtp:
                    smtp.starttls()
                    if os.getenv('SMTP_USERNAME'):
                        smtp.login(os.environ['SMTP_USERNAME'],os.getenv('SMTP_PASSWORD',''))
                    smtp.send_message(msg)
                db.commit()
            except Exception:
                db.rollback()
                raise HTTPException(503,'Password-reset delivery is temporarily unavailable.')
    return {'message':'If this account is eligible, a reset link has been sent.'}

class ResetConsume(Strict):
    token:str=Field(max_length=150)
    password:str=Field(min_length=12,max_length=128)

@app.post('/api/v1/auth/password-reset/consume')
def consume_reset(data:ResetConsume,db:Session=Depends(get_db)):
    r=db.scalar(select(ResetToken).where(ResetToken.token_hash==sha(data.token),ResetToken.used.is_(False),ResetToken.expires_at>now()).with_for_update())
    if not r:
        raise HTTPException(400,'Reset link is invalid, expired or already used.')
    u=db.get(User,r.user_id);u.password_hash=password(data.password);r.used=True
    db.execute(delete(AuthSession).where(AuthSession.user_id==u.id));db.commit()
    return {'message':'Password changed. Sign in with your new password.'}

@app.get('/api/v1/projects')
def projects(u:User=Depends(actor),db:Session=Depends(get_db)):
    return [project_view(db,p) for p in db.scalars(select(Project).where(Project.owner_id==u.id,Project.deleted_at.is_(None)).order_by(Project.updated_at.desc()))]

@app.post('/api/v1/projects',status_code=201)
def create_project(data:ProjectDraft,u:User=Depends(actor),db:Session=Depends(get_db)):
    if not data.name.strip():raise ValueError('Project name is required.')
    p=Project(owner_id=u.id,name=data.name.strip(),description=data.description.strip())
    db.add(p);db.flush();audit(db,u,'project.created',p.id);db.commit();return project_view(db,p)

@app.get('/api/v1/projects/{pid}')
def project(pid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    return project_view(db,owned(db,u,pid))

@app.patch('/api/v1/projects/{pid}')
def edit_project(pid:str,data:ProjectDraft,u:User=Depends(actor),db:Session=Depends(get_db)):
    p=owned(db,u,pid);p.name=data.name.strip();p.description=data.description.strip();p.updated_at=now()
    if not p.name:raise ValueError('Project name is required.')
    audit(db,u,'project.updated',pid);db.commit();return project_view(db,p)

@app.delete('/api/v1/projects/{pid}')
def delete_project(pid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    p=owned(db,u,pid);p.deleted_at=now()
    for r in db.scalars(select(Run).where(Run.project_id==pid,Run.state.in_(['QUEUED','RUNNING'])).with_for_update()):
        r.state='CANCELLED' if r.state=='QUEUED' else 'CANCELLING'
    for job in db.scalars(select(GenerationJob).where(GenerationJob.project_id==pid,GenerationJob.state.in_(['QUEUED','RUNNING'])).with_for_update()):
        job.state='CANCELLED' if job.state=='QUEUED' else 'CANCELLING'
        if job.state=='CANCELLED':job.finished_at=now();job.stage='Cancelled'
    audit(db,u,'project.deleted',pid);db.commit();return {'ok':True}

@app.put('/api/v1/projects/{pid}/area')
def save_area(pid:str,data:AreaDraft,u:User=Depends(actor),db:Session=Depends(get_db)):
    p=owned(db,u,pid)
    db.execute(select(Project).where(Project.id==pid).with_for_update())
    if data.crs!='EPSG:4326':raise ValueError('Boundary must declare EPSG:4326 longitude/latitude.')
    if db.scalar(select(Network.id).where(Network.project_id==pid,Network.status=='ACCEPTED')):
        raise HTTPException(409,'Accepted networks pin this boundary. Create a new project for another study area.')
    geo,_=domain.boundary(data.geometry)
    p.boundary=from_shape(shape(geo),srid=4326)
    db.flush()
    metric=db.scalar(text('SELECT ST_Area(boundary::geography) FROM projects WHERE id=:id'),{'id':pid})
    if metric>5_000_000:raise ValueError('Study area exceeds 5 km².')
    p.area_m2=metric;p.boundary_json=geo;p.updated_at=now()
    audit(db,u,'area.saved',pid,area_m2=metric);db.commit();return project_view(db,p)

@app.post('/api/v1/projects/{pid}/uploads',status_code=201)
async def upload(pid:str,file:UploadFile=File(...),u:User=Depends(actor),db:Session=Depends(get_db)):
    p=owned(db,u,pid)
    if not p.boundary_json:raise ValueError('Save a study area before importing a network.')
    extension=Path(file.filename or '').suffix.lower()
    if extension not in ['.csv','.geojson','.json','.inp']:raise ValueError('Supported network uploads: CSV, GeoJSON and self-contained SWMM .inp.')
    parts=[];size=0
    while part:=await file.read(1024*1024):
        size+=len(part)
        if size>50*1024*1024:raise HTTPException(413,'Maximum upload size is 50 MB.')
        parts.append(part)
    data=b''.join(parts)
    try:raw,columns=domain.parse_upload(data,extension)
    except (UnicodeError,json.JSONDecodeError):raise ValueError('File is not valid UTF-8 CSV, GeoJSON or SWMM input.')
    key=uid();target=STORE/key;target.write_bytes(data)
    a=Artifact(project_id=pid,original_name=Path(file.filename).name[:150],storage_key=key,sha256=hashlib.sha256(data).hexdigest(),size_bytes=size,media_type=extension)
    db.add(a);db.flush();audit(db,u,'network.uploaded',pid,artifact_id=a.id);db.commit()
    return {'artifact_id':a.id,'name':a.original_name,'size_bytes':size,'format':extension,'native_swmm':extension=='.inp','flow_units':raw.get('gauge_model',{}).get('flow_units'),'columns':columns,'target_fields':domain.FIELDS if extension!='.inp' else [],'feature_count':len(raw['features']),'preview':raw['features'][:5]}

@app.post('/api/v1/projects/{pid}/networks/validate',status_code=201)
def validate_network(pid:str,data:ImportDraft,u:User=Depends(actor),db:Session=Depends(get_db)):
    p=owned(db,u,pid);a=db.get(Artifact,data.artifact_id)
    if not a or a.project_id!=pid:raise HTTPException(404,'Upload not found.')
    if a.media_type!='.inp' and (data.source_crs!='EPSG:4326' or data.dimension_unit!='m' or data.coordinate_mode!='source_crs'):raise ValueError('CSV/GeoJSON require EPSG:4326 and metre dimensions. SWMM imports infer hydraulic units from FLOW_UNITS.')
    raw,_=domain.parse_upload((STORE/a.storage_key).read_bytes(),a.media_type)
    if a.media_type=='.inp':
        from .swmm_input import georeference
        from .swmm_check import verify_input
        verify_input(raw['gauge_model']['input_text'])
        raw=georeference(raw,data.source_crs,data.coordinate_mode,p.boundary_json)
    payload,report=domain.validate_network(raw,data.field_mapping,p.boundary_json,data.source_note)
    n=Network(project_id=pid,name=a.original_name,payload=payload,validation=report,digest=domain.digest(payload),source_note=data.source_note)
    db.add(n);db.flush();audit(db,u,'network.validated',pid,network_id=n.id,errors=len(report['errors']));db.commit();return network_view(n,True)

@app.get('/api/v1/projects/{pid}/networks')
def networks(pid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    owned(db,u,pid)
    return [network_view(n) for n in db.scalars(select(Network).where(Network.project_id==pid,Network.status!='SCENARIO').order_by(Network.created_at.desc()))]

@app.get('/api/v1/networks/{nid}')
def get_network(nid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    return network_view(network_owned(db,u,nid),True)

@app.post('/api/v1/networks/{nid}/accept')
def accept_network(nid:str,data:Acceptance,u:User=Depends(actor),db:Session=Depends(get_db)):
    n=network_owned(db,u,nid);db.execute(select(Project).where(Project.id==n.project_id).with_for_update());db.refresh(n)
    if n.status=='ACCEPTED':return network_view(n,True)
    if n.digest!=data.digest:raise HTTPException(409,'Network draft changed. Revalidate before acceptance.')
    if n.validation['errors']:raise ValueError('Resolve all blocking errors before acceptance.')
    if n.validation['warnings'] and not data.acknowledge_warnings:raise ValueError('Review and acknowledge the validation warnings.')
    # Revalidate the exact normalized records using the current rule set.
    p=owned(db,u,n.project_id)
    normalized,report=domain.validate_network(n.payload,{},p.boundary_json,n.source_note)
    if report['errors']:raise ValueError('Current validation rules reject this draft. Upload a corrected network.')
    n.payload=normalized;n.validation=report;n.digest=domain.digest(normalized)
    n.version=(db.scalar(select(func.max(Network.version)).where(Network.project_id==n.project_id)) or 0)+1;n.status='ACCEPTED'
    node_ids={}
    for f in n.payload['features']:
        props=f['properties']
        if props['kind'] in ['junction','outfall','storage']:
            item=Node(id=uid(),network_id=n.id,asset_key=props['id'],kind=props['kind'],geom=from_shape(shape(f['geometry']),srid=4326),invert_m=props['invert_m'],max_depth_m=props['max_depth_m'],source_label=props.get('source_label','Imported'))
            db.add(item);node_ids[props['id']]=item.id
    db.flush()
    for f in n.payload['features']:
        props=f['properties']
        if props['kind'] in ['pipe','channel']:
            db.add(Link(network_id=n.id,asset_key=props['id'],from_node_id=node_ids[props['from_node']],to_node_id=node_ids[props['to_node']],geom=from_shape(shape(f['geometry']),srid=4326),properties=props,source_label=props.get('source_label','Imported')))
        elif props['kind']=='catchment':
            catch_geom=shape(f['geometry']) if f['geometry'] else None
            if catch_geom is not None and catch_geom.geom_type=='Polygon':catch_geom=MultiPolygon([catch_geom])
            db.add(Catchment(network_id=n.id,asset_key=props['id'],outlet_node_id=node_ids[props['outlet_node']],geom=from_shape(catch_geom,srid=4326) if catch_geom is not None else None,properties=props,source_label=props.get('source_label','Imported')))
    p.updated_at=now();audit(db,u,'network.accepted',n.project_id,network_id=n.id,version=n.version);db.commit();return network_view(n,True)

@app.post('/api/v1/projects/{pid}/loads',status_code=201)
def save_load(pid:str,data:LoadDraft,u:User=Depends(actor),db:Session=Depends(get_db)):
    p=owned(db,u,pid);db.execute(select(Project).where(Project.id==pid).with_for_update())
    n=network_owned(db,u,data.network_id)
    if n.project_id!=pid or n.status!='ACCEPTED':raise ValueError('Select an accepted network in this project.')
    normal=domain.validate_load(data.model_dump(),n.payload)
    l=Load(project_id=pid,network_id=n.id,name=data.name.strip(),revision=(db.scalar(select(func.max(Load.revision)).where(Load.project_id==pid)) or 0)+1,payload=normal,digest=domain.digest(normal))
    db.add(l);db.flush();p.updated_at=now();audit(db,u,'load.saved',pid,load_id=l.id);db.commit();return load_view(l)

@app.get('/api/v1/projects/{pid}/loads')
def get_loads(pid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    owned(db,u,pid)
    return [load_view(l) for l in db.scalars(select(Load).where(Load.project_id==pid).order_by(Load.revision.desc()))]

@app.get('/api/v1/projects/{pid}/activity')
def activity(pid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    owned(db,u,pid)
    return [{'id':a.id,'action':a.action,'details':a.details,'created_at':a.created_at.isoformat()} for a in db.scalars(select(Audit).where(Audit.project_id==pid).order_by(Audit.created_at.desc()).limit(50))]

@app.post('/api/v1/projects/{pid}/runs',status_code=202)
def start_run(pid:str,data:RunDraft,u:User=Depends(actor),db:Session=Depends(get_db)):
    owned(db,u,pid)
    if not WORKER_TOKEN:raise HTTPException(503,'Simulation worker is not configured. Set GAUGE_WORKER_TOKEN and start the worker.')
    n=network_owned(db,u,data.network_id);l=db.get(Load,data.load_id)
    if n.project_id!=pid or n.status!='ACCEPTED' or not l or l.project_id!=pid or l.network_id!=n.id:raise ValueError('Run requires an accepted network and a load pinned to that network.')
    baseline=n;revision=None
    if data.scenario_revision_id:
        # BR-7: a scenario runs its effective network under a load pinned to its own baseline.
        revision=db.get(ScenarioRevision,data.scenario_revision_id);sc=db.get(Scenario,revision.scenario_id) if revision else None
        if not sc or sc.project_id!=pid or sc.deleted_at:raise HTTPException(404,'Scenario revision not found.')
        if sc.baseline_version_id!=n.id:raise ValueError('Choose a load saved on this scenario\'s baseline network.')
        n=db.get(Network,revision.effective_network_id)
    if l.payload['rainfall'] and not any(f['properties']['kind']=='catchment' for f in n.payload['features']):raise ValueError('Rainfall runs require catchments with runoff parameters. Add catchments or use point inflow.')
    if db.scalar(select(func.count(Run.id)).where(Run.project_id==pid,Run.state.in_(['QUEUED','RUNNING','CANCELLING'])))>=3:raise HTTPException(429,'This project already has three pending runs.')
    manifest={'application_version':VERSION,'network_id':n.id,'network_version':baseline.version,'baseline_network_id':baseline.id,'scenario':({'scenario_id':revision.scenario_id,'revision':revision.revision,'revision_id':revision.id,'content_hash':revision.content_hash} if revision else None),'network_hash':n.digest,'load_id':l.id,'load_hash':l.digest,'source_note':n.source_note,'units':l.payload['units'],'adapter_version':'gauge-swmm-0.3','metric_policy':'depth_90pct_surcharge_or_flooding_v1','assumptions':{'conduit_offsets_m':0,'catchment_pct_zero_imperv':25,'catchment_routing':'OUTLET','outfalls':'FREE','report_interval_s':60,'ponding':'disabled'},'estimated_output':True}
    if 'gauge_model' in n.payload:
        native=n.payload['gauge_model']
        manifest.update(adapter_version='gauge-native-swmm-0.4',original_input_sha256=native['input_sha256'],source_flow_units=native['flow_units'],spatial_quality=native['spatial_quality'],assumptions={'hydraulic_parameters':'preserved from original model','load_policy':'Gauge rainfall and inflows replace source loads','routing':native['options'].get('FLOW_ROUTING'),'solver_output_units':'converted to SI'})
    r=Run(project_id=pid,network_id=n.id,load_id=l.id,manifest=manifest,baseline_version_id=baseline.id,scenario_revision_id=revision.id if revision else None)
    db.add(r);db.flush();audit(db,u,'run.queued',pid,run_id=r.id,scenario_revision_id=r.scenario_revision_id);db.commit();return run_view(r)

@app.get('/api/v1/projects/{pid}/runs')
def runs(pid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    owned(db,u,pid)
    return [run_view(r) for r in db.scalars(select(Run).where(Run.project_id==pid).order_by(Run.created_at.desc()).limit(100))]

def owned_run(db,u,rid):
    r=db.get(Run,rid)
    if not r:raise HTTPException(404,'Run not found.')
    owned(db,u,r.project_id);return r

@app.get('/api/v1/runs/{rid}')
def get_run(rid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    return run_view(owned_run(db,u,rid))

@app.post('/api/v1/runs/{rid}/cancel')
def cancel_run(rid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    r=owned_run(db,u,rid);db.execute(select(Run).where(Run.id==rid).with_for_update());db.refresh(r)
    if r.state=='QUEUED':r.state='CANCELLED';r.finished_at=now()
    elif r.state=='RUNNING':r.state='CANCELLING'
    audit(db,u,'run.cancel_requested',r.project_id,run_id=rid);db.commit();return run_view(r)

@app.get('/api/v1/runs/{rid}/results')
def results(rid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    r=owned_run(db,u,rid)
    if r.state!='SUCCEEDED' or not r.result_key:raise HTTPException(409,'Results are available only for a successful completed run.')
    return json.loads((STORE/r.result_key).read_text())

@app.get('/api/v1/runs/{rid}/report')
def report(rid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from xml.sax.saxutils import escape
    r=owned_run(db,u,rid)
    if r.state!='SUCCEEDED':raise HTTPException(409,'A successful run is required for a capacity report.')
    p=owned(db,u,r.project_id);n=db.get(Network,r.network_id);l=db.get(Load,r.load_id)
    font_dir=Path(__file__).resolve().parents[1]/'fonts'
    if 'GaugeSans' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('GaugeSans',str(font_dir/'DejaVuSans.ttf')))
        pdfmetrics.registerFont(TTFont('GaugeSansBold',str(font_dir/'DejaVuSans-Bold.ttf')))
    stream=io.BytesIO();styles=getSampleStyleSheet();story=[]
    for style in styles.byName.values():
        style.fontName='GaugeSansBold' if style.name in ['Title','Heading1','Heading2','Heading3'] else 'GaugeSans'
        style.textColor=colors.HexColor('#203d49')
    styles['BodyText'].fontSize=9;styles['BodyText'].leading=14
    def para(value,style='BodyText'):story.append(Paragraph(escape(str(value)),styles[style]));story.append(Spacer(1,9))
    para('Gauge drainage capacity assessment','Title');para(p.name,'Heading1');para(f'Run {r.id} | Generated {now().isoformat()}')
    para('Simulated estimates for planning. This report does not certify engineering safety. Engineering review is required before construction.')
    para('Study area and inputs','Heading2');para(f'Area: {p.area_m2/1e6:.4f} km² | Network version: {n.version} | Load: {l.name} (revision {l.revision})');para(f'Source: {n.source_note}');para(f'Network SHA256: {n.digest}');para(f'Load SHA256: {l.digest}')
    para('Hydraulic summary','Heading2')
    units={'overflow_volume_m3':'m³','first_overflow_s':'s','peak_depth_m':'m','overflow_duration_s':'s'}
    metric_rows=[('Overall verdict',r.summary['verdict']),('Overflow points',r.summary['overflow_point_count']),('Modeled overflow volume',f"{r.summary['overflow_volume_m3']:.3f} m³"),('First observed overflow',f"{r.summary['first_overflow_s']:.2f} s" if r.summary['first_overflow_s'] is not None else 'None observed'),('Peak modeled depth',f"{r.summary['peak_depth_m']:.4f} m")]
    rows=[['Metric','Value']]+[[Paragraph(escape(str(k)),styles['BodyText']),Paragraph(escape(str(v)),styles['BodyText'])] for k,v in metric_rows]
    t=Table(rows,colWidths=[280,200]);t.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),'GaugeSans'),('FONTSIZE',(0,0),(-1,-1),9),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#173d4b')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#d9d9d9')),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]));story.append(t)
    para('Assumptions and diagnostics','Heading2');para(json.dumps(r.manifest.get('assumptions',{})));para(json.dumps(r.summary.get('diagnostics',{})));para('Flooding is represented at modeled nodes. No calibrated 2D surface flood extent is computed. Reference/synthetic networks do not establish measured conditions at a real location.')
    para('Reproducibility','Heading2');para(json.dumps(r.manifest));para('No basemap is reproduced in this report. Uploaded source attribution is retained above.')
    SimpleDocTemplate(stream,title='Gauge capacity assessment',leftMargin=48,rightMargin=48,topMargin=48,bottomMargin=48).build(story)
    stream.seek(0)
    return StreamingResponse(stream,media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="Gauge_Report_{rid[:8]}.pdf"'})

@app.get('/api/v1/projects/{pid}/export')
def export_project(pid:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    p=owned(db,u,pid)
    return JSONResponse({'project':project_view(db,p),'networks':[network_view(n,True) for n in db.scalars(select(Network).where(Network.project_id==pid))],'loads':[load_view(l) for l in db.scalars(select(Load).where(Load.project_id==pid))],'runs':[run_view(r) for r in db.scalars(select(Run).where(Run.project_id==pid))]},headers={'Content-Disposition':'attachment; filename="Gauge_Project.json"'})

@app.get('/api/v1/admin/users')
def users(u:User=Depends(admin),db:Session=Depends(get_db)):
    return [user_view(x) for x in db.scalars(select(User).order_by(User.created_at))]

class UserChange(Strict):
    role:str
    active:bool

@app.patch('/api/v1/admin/users/{user_id}')
def manage_user(user_id:str,data:UserChange,u:User=Depends(admin),db:Session=Depends(get_db)):
    if data.role not in ['User','Admin']:raise ValueError('Role must be User or Admin.')
    locked=list(db.scalars(select(User).where(User.role=='Admin').order_by(User.id).with_for_update()))
    target=db.get(User,user_id)
    if not target:raise HTTPException(404,'Account not found.')
    if target.role=='Admin' and target.active and (data.role!='Admin' or not data.active) and len([x for x in locked if x.active])<=1:raise HTTPException(409,'The last active administrator cannot be removed or deactivated.')
    target.role=data.role;target.active=data.active;audit(db,u,'admin.account_changed',user_id=user_id,role=data.role,active=data.active);db.commit();return user_view(target)

def worker_auth(request:Request):
    token=request.headers.get('X-Worker-Token','')
    if not WORKER_TOKEN or not secrets.compare_digest(token,WORKER_TOKEN):raise HTTPException(403,'Invalid worker authentication.')
    app.state.worker_seen=now()

@app.post('/api/internal/claim',dependencies=[Depends(worker_auth)])
def claim(db:Session=Depends(get_db)):
    expired=list(db.scalars(select(Run).where(Run.state.in_(['RUNNING','CANCELLING']),Run.heartbeat_at<now()-timedelta(seconds=90)).with_for_update(skip_locked=True)))
    for r in expired:
        r.state='CANCELLED' if r.state=='CANCELLING' else 'FAILED';r.error='Worker lease expired. Start a new run to retry.';r.finished_at=now()
    r=db.scalar(select(Run).join(Project,Run.project_id==Project.id).where(Run.state=='QUEUED',Project.deleted_at.is_(None)).order_by(Run.created_at).with_for_update(skip_locked=True,of=Run))
    if not r:db.commit();return {'job':None}
    r.state='RUNNING';r.attempt=secrets.token_hex(24);r.heartbeat_at=now()
    n=db.get(Network,r.network_id);l=db.get(Load,r.load_id);db.commit()
    return {'job':{'id':r.id,'attempt':r.attempt,'network':n.payload,'load':l.payload,'manifest':r.manifest}}

class Progress(Strict):
    attempt:str
    progress:float=Field(ge=0,le=1)

@app.post('/api/internal/runs/{rid}/progress',dependencies=[Depends(worker_auth)])
def progress(rid:str,data:Progress,db:Session=Depends(get_db)):
    r=db.scalar(select(Run).where(Run.id==rid).with_for_update())
    if not r or r.attempt!=data.attempt or r.state not in ['RUNNING','CANCELLING']:return {'cancel':True}
    r.heartbeat_at=now();r.progress=max(r.progress,data.progress);cancel=r.state=='CANCELLING';db.commit();return {'cancel':cancel}

class Completion(Strict):
    attempt:str
    state:str
    result:dict|None=None
    error:str|None=Field(default=None,max_length=2000)

@app.post('/api/internal/runs/{rid}/complete',dependencies=[Depends(worker_auth)])
def complete(rid:str,data:Completion,db:Session=Depends(get_db)):
    r=db.scalar(select(Run).where(Run.id==rid).with_for_update())
    if not r or r.attempt!=data.attempt or r.state not in ['RUNNING','CANCELLING']:raise HTTPException(409,'Run attempt is no longer active.')
    p=db.get(Project,r.project_id)
    if r.state=='CANCELLING' or p.deleted_at or data.state=='CANCELLED':r.state='CANCELLED'
    elif data.state=='SUCCEEDED' and data.result and data.result.get('summary') and data.result.get('series'):
        key=uid();path=STORE/key
        path.write_text(json.dumps(data.result,allow_nan=False,separators=(',',':')))
        r.result_key=key;r.summary=data.result['summary'];r.manifest={**r.manifest,'solver':data.result.get('solver',{}),'artifact_sha256':hashlib.sha256(path.read_bytes()).hexdigest()};r.state='SUCCEEDED';r.progress=1
    else:r.state='FAILED';r.error=data.error or 'Worker did not return a complete validated result.'
    r.finished_at=now();audit(db,None,'run.'+r.state.lower(),r.project_id,run_id=rid);db.commit();return run_view(r)

from .generation_routes import register_generation_routes
register_generation_routes(app,actor,owned,audit,WORKER_TOKEN)
from .model_review_routes import register_model_review_routes
register_model_review_routes(app,actor,owned,network_owned,audit,network_view,project_view)
from .scenario_routes import register_scenario_routes
register_scenario_routes(app,actor,admin,audit)
from .scenario_routes import register_scenario_engine_routes
register_scenario_engine_routes(app,actor,owned,network_owned,audit)
from .scenario_routes import register_comparison_routes
register_comparison_routes(app,actor,owned,audit,STORE,Path(__file__).resolve().parents[1]/'fonts')
from .scenario_routes import register_assistant_routes
register_assistant_routes(app,actor,owned,audit,STORE)

# Built React client is served from the same origin for native and container runs.
FRONTEND=Path(__file__).resolve().parents[2]/'frontend'/'dist'
if FRONTEND.exists():
    app.mount('/',StaticFiles(directory=FRONTEND,html=True),name='frontend')
