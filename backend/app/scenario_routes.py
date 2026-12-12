"""Scenario, intervention and catalogue routes (FR-18..FR-22, FR-27).

Kept out of main.py so the scenario slice can grow without enlarging that file.
This first increment exposes the intervention catalogue; scenario and comparison
routes are added on top of the same register function.
"""
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from . import catalogue
from .models import get_db


class CatalogueParameter(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(pattern=r'^[a-z][a-z0-9_]{1,40}$')
    label: str = Field(min_length=1, max_length=80)
    unit: str = Field(max_length=10)
    min: float
    max: float
    default: float
    step: float = Field(gt=0)


class CatalogueItemDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    type_code: str = Field(pattern=r'^[a-z][a-z0-9_]{1,29}$')
    label: str = Field(min_length=2, max_length=80)
    target_kind: str = Field(pattern=r'^(pipe|node_pair|junction|catchment)$')
    parameters: list[CatalogueParameter] = Field(min_length=1, max_length=10)
    unit_cost: float | None = Field(default=None, ge=0)
    cost_unit: str = Field(max_length=20)
    cost_basis: str = Field(max_length=40)
    source_note: str | None = Field(default=None, max_length=500)


class CatalogueDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    cost_year: int = Field(ge=2000, le=2100)
    note: str = Field(default='', max_length=500)
    items: list[CatalogueItemDraft] = Field(min_length=1, max_length=30)


def register_scenario_routes(app, actor, admin, audit):

    @app.get('/api/v1/catalogue/current')
    def catalogue_current(u=Depends(actor), db: Session = Depends(get_db)):
        version = catalogue.current(db)
        if not version:
            raise HTTPException(503, 'No intervention catalogue is published. Run init-db to seed catalogue v1.')
        return catalogue.view(db, version)

    @app.post('/api/v1/admin/catalogue', status_code=201)
    def catalogue_publish(data: CatalogueDraft, u=Depends(admin), db: Session = Depends(get_db)):
        meta = {'currency': data.currency, 'cost_year': data.cost_year, 'note': data.note.strip()}
        version = catalogue.publish(db, meta, [i.model_dump() for i in data.items], author_id=u.id)
        audit(db, u, 'catalogue.published', version_id=version.id, version_no=version.version_no)
        db.commit()
        return catalogue.view(db, version)
