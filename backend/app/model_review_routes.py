"""Owner-reviewed native model extent; never bypass acceptance validation."""
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from shapely.geometry import shape
from geoalchemy2.shape import from_shape

from .models import Project, Network, get_db, now
from .model_review import extent_proposal
from . import domain


class ExtentReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    proposal_digest:str=Field(pattern=r'^[a-f0-9]{64}$')
    acknowledge_extent_change:bool


def register_model_review_routes(app,actor,owned,network_owned,audit,network_view,project_view):
    def proposal(db,u,n):
        if n.status!='DRAFT':raise HTTPException(409,'Accepted networks cannot be revised.')
        p=owned(db,u,n.project_id)
        return p,extent_proposal(n.payload,p.boundary_json,n.source_note)

    @app.get('/api/v1/networks/{nid}/extent-review')
    def preview(nid:str,u=Depends(actor),db:Session=Depends(get_db)):
        n=network_owned(db,u,nid)
        _,review=proposal(db,u,n)
        return review

    @app.post('/api/v1/networks/{nid}/extent-review')
    def apply(nid:str,data:ExtentReview,u=Depends(actor),db:Session=Depends(get_db)):
        n=network_owned(db,u,nid)
        db.execute(select(Project).where(Project.id==n.project_id).with_for_update())
        db.refresh(n)
        p=owned(db,u,n.project_id);db.refresh(p)
        if p.deleted_at:raise HTTPException(404,'Project not found.')
        if not data.acknowledge_extent_change:raise ValueError('Review and acknowledge the proposed study area before applying it.')
        if db.scalar(select(func.count(Network.id)).where(Network.project_id==p.id,Network.status=='ACCEPTED')):
            raise HTTPException(409,'The study area is pinned by an accepted network. Use a separate project for a different model extent.')
        p,review=proposal(db,u,n)
        if review['proposal_digest']!=data.proposal_digest:
            raise HTTPException(409,'The project or draft changed. Open a fresh extent preview.')
        if review['validation']['errors']:
            raise ValueError('This preview still has blocking errors. Resolve them before applying the extent.')
        previous_digest=n.digest;previous_area=p.boundary_json
        model=review['network']['gauge_model']
        model['extent_review']={'previous_boundary':previous_area,'previous_area_m2':review['current_area_m2'],
                               'adopted_area_m2':review['area_m2'],'reviewed_at':now().isoformat()}
        normalized,report=domain.validate_network(review['network'],{},review['boundary'],n.source_note)
        if report['errors']:raise ValueError('Reviewed model still has blocking errors.')
        p.boundary_json=review['boundary'];p.boundary=from_shape(shape(review['boundary']),srid=4326)
        p.area_m2=review['area_m2'];p.updated_at=now()
        n.payload=normalized;n.validation=report;n.digest=domain.digest(normalized)
        audit(db,u,'network.extent_reviewed',p.id,network_id=n.id,previous_digest=previous_digest,
              current_digest=n.digest,previous_boundary=previous_area,new_boundary=review['boundary'],
              map_repairs=review['repairs'],hydraulic_input_unchanged=True)
        db.commit()
        return {'network':network_view(n,True),'project':project_view(db,p)}
