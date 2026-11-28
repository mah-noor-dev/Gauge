"""Durable generation queue with ownership, leases, cancellation and stale-area checks."""
import secrets
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from .models import GenerationJob, Project, Network, get_db, now
from . import domain
from .generation import make_config


class GenerationDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name:str = Field(min_length=2,max_length=150)
    acknowledge_estimated:bool


class GenerationProgress(BaseModel):
    model_config = ConfigDict(extra='forbid')
    attempt:str
    stage:str = Field(max_length=150)


class GenerationCompletion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    attempt:str
    state:str = Field(pattern=r'^(SUCCEEDED|FAILED|CANCELLED)$')
    result:dict|None=None
    error:str|None=Field(default=None,max_length=2000)


def view(job):
    return {'id':job.id,'name':job.name,'state':job.state,'stage':job.stage,
            'network_id':job.network_id,'error':job.error,'config':job.config,
            'source_manifest':job.source_manifest,'created_at':job.created_at.isoformat(),
            'finished_at':job.finished_at.isoformat() if job.finished_at else None}


def register_generation_routes(app, actor, owned, audit, worker_token):
    def internal(request:Request):
        if not worker_token or not secrets.compare_digest(request.headers.get('X-Worker-Token',''),worker_token):
            raise HTTPException(403,'Invalid worker authentication.')
        app.state.generation_worker_seen=now()

    @app.post('/api/v1/projects/{pid}/generation',status_code=202)
    def create(pid:str,data:GenerationDraft,u=Depends(actor),db:Session=Depends(get_db)):
        project=owned(db,u,pid)
        db.execute(select(Project).where(Project.id==pid).with_for_update())
        db.refresh(project)
        if project.deleted_at:raise HTTPException(404,'Project not found.')
        if not project.boundary_json:
            raise ValueError('Save a study area before generating a network.')
        if not data.acknowledge_estimated:
            raise ValueError('Acknowledge that generated infrastructure is estimated.')
        name=data.name.strip()
        if len(name)<2:
            raise ValueError('Enter a network name with at least two non-space characters.')
        if not worker_token:
            raise HTTPException(503,'Network generation worker is not configured.')
        if db.scalar(select(GenerationJob.id).where(GenerationJob.project_id==pid,GenerationJob.state.in_(['QUEUED','RUNNING','CANCELLING']))):
            raise HTTPException(409,'This project already has an active generation job.')
        config=make_config(project.boundary_json,Path('.'),'generated')
        job=GenerationJob(project_id=pid,name=name,area_digest=domain.digest(project.boundary_json),
                          boundary_json=project.boundary_json,config={'bbox':config['bbox'],'generator':'SWMManywhere','run_model':False})
        db.add(job);db.flush();audit(db,u,'generation.queued',pid,job_id=job.id);db.commit()
        return view(job)

    @app.get('/api/v1/projects/{pid}/generation')
    def list_jobs(pid:str,u=Depends(actor),db:Session=Depends(get_db)):
        owned(db,u,pid)
        return [view(j) for j in db.scalars(select(GenerationJob).where(GenerationJob.project_id==pid).order_by(GenerationJob.created_at.desc()).limit(30))]

    @app.post('/api/v1/projects/{pid}/generation/{jid}/cancel')
    def cancel(pid:str,jid:str,u=Depends(actor),db:Session=Depends(get_db)):
        owned(db,u,pid)
        job=db.scalar(select(GenerationJob).where(GenerationJob.id==jid,GenerationJob.project_id==pid).with_for_update())
        if not job:raise HTTPException(404,'Generation job not found.')
        if job.state=='QUEUED':job.state='CANCELLED';job.finished_at=now();job.stage='Cancelled'
        elif job.state=='RUNNING':job.state='CANCELLING';job.stage='Cancelling'
        elif job.state!='CANCELLING':raise HTTPException(409,'This job is already finished.')
        audit(db,u,'generation.cancel_requested',pid,job_id=jid);db.commit();return view(job)

    @app.post('/api/internal/generation/claim',dependencies=[Depends(internal)])
    def claim(db:Session=Depends(get_db)):
        for job in db.scalars(select(GenerationJob).where(GenerationJob.state.in_(['RUNNING','CANCELLING']),GenerationJob.heartbeat_at<now()-timedelta(seconds=90)).with_for_update(skip_locked=True)):
            job.state='CANCELLED' if job.state=='CANCELLING' else 'FAILED'
            job.error='Generation worker lease expired; start a new job to retry.';job.finished_at=now();job.stage='Stopped'
        job=db.scalar(select(GenerationJob).join(Project,Project.id==GenerationJob.project_id).where(GenerationJob.state=='QUEUED',Project.deleted_at.is_(None)).order_by(GenerationJob.created_at).with_for_update(skip_locked=True,of=GenerationJob))
        if not job:db.commit();return {'job':None}
        job.state='RUNNING';job.attempt=secrets.token_hex(24);job.heartbeat_at=now();job.stage='Downloading and generating network'
        db.commit();return {'job':{'id':job.id,'attempt':job.attempt,'boundary':job.boundary_json,'config':job.config}}

    @app.post('/api/internal/generation/{jid}/progress',dependencies=[Depends(internal)])
    def heartbeat(jid:str,data:GenerationProgress,db:Session=Depends(get_db)):
        job=db.scalar(select(GenerationJob).where(GenerationJob.id==jid).with_for_update())
        if not job or job.attempt!=data.attempt or job.state not in ['RUNNING','CANCELLING']:
            return {'cancel':True}
        project=db.get(Project,job.project_id)
        cancel=job.state=='CANCELLING' or project.deleted_at is not None
        job.heartbeat_at=now()
        if not cancel:job.stage=data.stage
        db.commit();return {'cancel':cancel}

    @app.post('/api/internal/generation/{jid}/complete',dependencies=[Depends(internal)])
    def complete(jid:str,data:GenerationCompletion,db:Session=Depends(get_db)):
        # Match project deletion's project -> job lock order; reload after locking.
        snapshot=db.get(GenerationJob,jid)
        if not snapshot:raise HTTPException(409,'Generation attempt is no longer active.')
        project=db.scalar(select(Project).where(Project.id==snapshot.project_id).with_for_update())
        db.refresh(project)
        job=db.scalar(select(GenerationJob).where(GenerationJob.id==jid).with_for_update().execution_options(populate_existing=True))
        if not job or job.attempt!=data.attempt or job.state not in ['RUNNING','CANCELLING']:
            raise HTTPException(409,'Generation attempt is no longer active.')
        if job.state=='CANCELLING' or project.deleted_at or data.state=='CANCELLED':
            job.state='CANCELLED';job.stage='Cancelled'
        elif data.state=='SUCCEEDED' and data.result:
            if domain.digest(project.boundary_json)!=job.area_digest:
                job.state='FAILED';job.error='Study area changed during generation. Run generation again for the current area.';job.stage='Area changed'
            else:
                raw=data.result.get('network',{})
                if 'gauge_model' not in raw or not raw['gauge_model'].get('generator'):
                    raise ValueError('Generation worker must return a native model with generator provenance.')
                note='Estimated drainage infrastructure generated with SWMManywhere; not surveyed. Review source coverage, hydraulic assumptions and outfall placement.'
                payload,report=domain.validate_network(raw,{},project.boundary_json,note)
                network=Network(project_id=job.project_id,name=job.name,payload=payload,validation=report,digest=domain.digest(payload),source_note=note)
                db.add(network);db.flush();job.network_id=network.id;job.source_manifest=data.result.get('manifest',{})
                job.state='NEEDS_REVIEW' if report['errors'] else 'SUCCEEDED';job.stage='Review validation errors' if report['errors'] else 'Ready for review and acceptance'
                audit(db,None,'generation.model_created',job.project_id,job_id=job.id,network_id=network.id,blocking_errors=len(report['errors']))
        else:
            job.state='FAILED';job.stage='Generation failed';job.error=data.error or 'Generation worker returned no complete model.'
        job.finished_at=now();db.commit();return view(job)
