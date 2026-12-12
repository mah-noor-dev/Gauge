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


# ------------------------------------------------------------------ scenarios

class ScenarioDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=2, max_length=120)
    baseline_network_id: str


class InterventionDraft(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    type_code: str = Field(max_length=30)
    targets: dict[str, str] = Field(default_factory=dict)
    params: dict[str, float] = Field(default_factory=dict)


class InterventionApply(InterventionDraft):
    expected_revision: int = Field(ge=1)
    origin: str = Field(default='form', pattern=r'^(form|ai)$')


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: str = Field(pattern=r'^(user|assistant)$')
    content: str = Field(max_length=2000)


class AssistantCommand(BaseModel):
    model_config = ConfigDict(extra='forbid')
    message: str = Field(min_length=2, max_length=1000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)


class ExplainQuestion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(min_length=2, max_length=1000)


def register_scenario_engine_routes(app, actor, owned, network_owned, audit):
    from sqlalchemy import select
    from . import domain, scenario as engine
    from .models import Scenario, ScenarioRevision, Network, CatalogueVersion, CatalogueItem, Run, now

    def items_for(db, catalogue_version_id):
        rows = db.scalars(select(CatalogueItem).where(CatalogueItem.catalogue_version_id == catalogue_version_id))
        return {i.type_code: {'type_code': i.type_code, 'target_kind': i.target_kind, 'parameters': i.parameters,
                              'unit_cost': i.unit_cost, 'cost_unit': i.cost_unit, 'cost_basis': i.cost_basis} for i in rows}

    def revision_view(r):
        costs = [i['cost'] for i in r.interventions if i['cost']['cost_basis'] != 'not_applicable']
        available = all(c['available'] for c in costs)
        first = r.interventions[0]['cost'] if r.interventions else None
        return {'id': r.id, 'revision': r.revision, 'effective_network_id': r.effective_network_id,
                'catalogue_version_id': r.catalogue_version_id, 'interventions': r.interventions,
                'content_hash': r.content_hash, 'created_at': r.created_at.isoformat(),
                'total_cost': {'available': available and bool(costs), 'total': sum(c['total'] for c in costs) if available and costs else None,
                               'currency': first['currency'] if first else None, 'cost_year': first['cost_year'] if first else None}}

    def scenario_view(db, sc, full=False):
        revs = list(db.scalars(select(ScenarioRevision).where(ScenarioRevision.scenario_id == sc.id).order_by(ScenarioRevision.revision)))
        ids = [r.id for r in revs]
        runs = list(db.scalars(select(Run).where(Run.scenario_revision_id.in_(ids)).order_by(Run.created_at.desc()))) if ids else []
        value = {'id': sc.id, 'project_id': sc.project_id, 'name': sc.name, 'baseline_network_id': sc.baseline_version_id,
                 'current_revision': sc.current_revision, 'created_at': sc.created_at.isoformat(),
                 'latest': revision_view(revs[-1]),
                 'runs': [{'id': r.id, 'scenario_revision_id': r.scenario_revision_id, 'load_id': r.load_id, 'state': r.state,
                           'summary': r.summary, 'created_at': r.created_at.isoformat()} for r in runs]}
        if full:
            value['revisions'] = [revision_view(r) for r in revs]
        return value

    def scenario_owned(db, u, sid, lock=False):
        query = select(Scenario).where(Scenario.id == sid, Scenario.deleted_at.is_(None))
        sc = db.scalar(query.with_for_update() if lock else query)
        if not sc:
            raise HTTPException(404, 'Scenario not found.')
        owned(db, u, sc.project_id)
        return sc

    def current_rev(db, sc):
        return db.scalar(select(ScenarioRevision).where(ScenarioRevision.scenario_id == sc.id, ScenarioRevision.revision == sc.current_revision))

    def context(db, u, sc):
        project = owned(db, u, sc.project_id)
        baseline = db.get(Network, sc.baseline_version_id)
        rev = current_rev(db, sc)
        cat = db.get(CatalogueVersion, rev.catalogue_version_id)
        return project, baseline, rev, cat, items_for(db, cat.id), {'currency': cat.currency, 'cost_year': cat.cost_year}

    def drafts_of(rev):
        return [{'type_code': i['type_code'], 'targets': i['targets'], 'params': i['params']} for i in rev.interventions]

    def run_engine(project, baseline, drafts, items, meta):
        try:
            return engine.build(baseline.payload, drafts, items, meta, project.boundary_json, baseline.source_note)
        except engine.InterventionError as exc:
            raise HTTPException(422, str(exc))

    def save_revision(db, u, sc, baseline, cat, drafts_result, number):
        payload, report, applied = drafts_result
        if applied:
            net = Network(project_id=sc.project_id, name=f'{sc.name} · revision {number}', version=None, status='SCENARIO',
                          origin='scenario', parent_version_id=baseline.id, payload=payload, validation=report,
                          digest=domain.digest(payload), source_note=baseline.source_note)
            db.add(net)
            db.flush()
            effective = net.id
        else:
            effective = baseline.id  # an empty scenario is the baseline itself
        clean = [{k: i[k] for k in ['type_code', 'targets', 'params']} for i in applied]
        rev = ScenarioRevision(scenario_id=sc.id, revision=number, catalogue_version_id=cat.id, effective_network_id=effective,
                               interventions=applied, author_id=u.id,
                               content_hash=domain.digest({'baseline': baseline.digest, 'catalogue': cat.content_hash, 'interventions': clean}))
        db.add(rev)
        sc.current_revision = number
        db.flush()
        return rev

    @app.post('/api/v1/projects/{pid}/scenarios', status_code=201)
    def create_scenario(pid: str, data: ScenarioDraft, u=Depends(actor), db: Session = Depends(get_db)):
        owned(db, u, pid)
        base = network_owned(db, u, data.baseline_network_id)
        if base.project_id != pid or base.status != 'ACCEPTED':
            raise HTTPException(422, 'A scenario must start from an accepted network of this project.')
        cat = catalogue.current(db)
        if not cat:
            raise HTTPException(503, 'No intervention catalogue is published.')
        sc = Scenario(project_id=pid, baseline_version_id=base.id, name=data.name.strip(), current_revision=1)
        db.add(sc)
        db.flush()
        save_revision(db, u, sc, base, cat, (base.payload, base.validation, []), 1)
        audit(db, u, 'scenario.created', pid, scenario_id=sc.id, baseline_network_id=base.id)
        db.commit()
        return scenario_view(db, sc, True)

    @app.get('/api/v1/projects/{pid}/scenarios')
    def list_scenarios(pid: str, u=Depends(actor), db: Session = Depends(get_db)):
        owned(db, u, pid)
        rows = db.scalars(select(Scenario).where(Scenario.project_id == pid, Scenario.deleted_at.is_(None)).order_by(Scenario.created_at.desc()))
        return [scenario_view(db, sc) for sc in rows]

    @app.get('/api/v1/scenarios/{sid}')
    def get_scenario(sid: str, u=Depends(actor), db: Session = Depends(get_db)):
        return scenario_view(db, scenario_owned(db, u, sid), True)

    @app.delete('/api/v1/scenarios/{sid}', status_code=204)
    def delete_scenario(sid: str, u=Depends(actor), db: Session = Depends(get_db)):
        sc = scenario_owned(db, u, sid, lock=True)
        sc.deleted_at = now()
        audit(db, u, 'scenario.deleted', sc.project_id, scenario_id=sid)
        db.commit()

    @app.post('/api/v1/scenarios/{sid}/interventions/preview')
    def preview(sid: str, data: InterventionDraft, u=Depends(actor), db: Session = Depends(get_db)):
        sc = scenario_owned(db, u, sid)
        project, baseline, rev, cat, items, meta = context(db, u, sc)
        try:
            payload, report, applied = engine.build(baseline.payload, drafts_of(rev) + [data.model_dump()], items, meta,
                                                    project.boundary_json, baseline.source_note)
        except engine.InterventionError as exc:
            return {'ok': False, 'errors': [str(exc)], 'diff': None, 'affected': None, 'cost': None}
        last = applied[-1]
        return {'ok': True, 'errors': [], 'intervention': {k: last[k] for k in ['type_code', 'targets', 'params']},
                'diff': last['diff'], 'cost': last['cost'], 'affected': engine.affected(payload, last['diff']),
                'warnings': report['warnings'], 'based_on_revision': rev.revision}

    @app.post('/api/v1/scenarios/{sid}/interventions', status_code=201)
    def apply(sid: str, data: InterventionApply, u=Depends(actor), db: Session = Depends(get_db)):
        sc = scenario_owned(db, u, sid, lock=True)
        if sc.current_revision != data.expected_revision:
            raise HTTPException(409, f'Scenario changed (now revision {sc.current_revision}). Reload and try again.')
        project, baseline, rev, cat, items, meta = context(db, u, sc)
        draft = data.model_dump(exclude={'expected_revision', 'origin'})
        result = run_engine(project, baseline, drafts_of(rev) + [draft], items, meta)
        new = save_revision(db, u, sc, baseline, cat, result, rev.revision + 1)
        audit(db, u, 'scenario.intervention_applied', sc.project_id, scenario_id=sid, revision=new.revision, type_code=data.type_code, origin=data.origin)
        if data.origin == 'ai':
            audit(db, u, 'ai.proposal_confirmed', sc.project_id, scenario_id=sid, revision=new.revision, type_code=data.type_code)
        db.commit()
        return scenario_view(db, sc, True)

    @app.delete('/api/v1/scenarios/{sid}/interventions/{index}')
    def remove(sid: str, index: int, expected_revision: int, u=Depends(actor), db: Session = Depends(get_db)):
        sc = scenario_owned(db, u, sid, lock=True)
        if sc.current_revision != expected_revision:
            raise HTTPException(409, f'Scenario changed (now revision {sc.current_revision}). Reload and try again.')
        project, baseline, rev, cat, items, meta = context(db, u, sc)
        drafts = drafts_of(rev)
        if not 0 <= index < len(drafts):
            raise HTTPException(404, 'Intervention not found in the current revision.')
        removed = drafts.pop(index)
        result = run_engine(project, baseline, drafts, items, meta)
        new = save_revision(db, u, sc, baseline, cat, result, rev.revision + 1)
        audit(db, u, 'scenario.intervention_removed', sc.project_id, scenario_id=sid, revision=new.revision, type_code=removed['type_code'])
        db.commit()
        return scenario_view(db, sc, True)

    @app.post('/api/v1/scenarios/{sid}/assistant')
    def assistant_command(sid: str, data: AssistantCommand, u=Depends(actor), db: Session = Depends(get_db)):
        """FR-23/24: turn a request into a validated proposal. Saves nothing (BR-4)."""
        from . import assistant as ai
        sc = scenario_owned(db, u, sid)
        project, baseline, rev, cat, items, meta = context(db, u, sc)
        effective = db.get(Network, rev.effective_network_id)
        full_items = catalogue.view(db, cat)['items']
        try:
            reply = ai.chat(ai.command_messages(data.message, [h.model_dump() for h in data.history], full_items, effective.payload, drafts_of(rev)))
        except ai.AssistantUnavailable as exc:
            raise HTTPException(503, str(exc))
        kind, message, proposal, defaulted = ai.parse_command(reply, full_items)
        out = {'kind': kind, 'message': message, 'based_on_revision': rev.revision, 'proposal': None, 'preview': None, 'defaulted': defaulted}
        if proposal:
            try:
                payload, report, applied = engine.build(baseline.payload, drafts_of(rev) + [proposal], items, meta, project.boundary_json, baseline.source_note)
            except engine.InterventionError as exc:
                # The model's proposal breaks a rule: show why, apply nothing.
                out.update(kind='invalid', message=f'The proposed change was rejected: {exc} Nothing was applied.')
            else:
                last = applied[-1]
                out['proposal'] = {k: last[k] for k in ['type_code', 'targets', 'params']}
                out['preview'] = {'diff': last['diff'], 'cost': last['cost'], 'affected': engine.affected(payload, last['diff']), 'warnings': report['warnings']}
        audit(db, u, 'ai.command', sc.project_id, scenario_id=sid, revision=rev.revision, outcome=out['kind'],
              type_code=(out['proposal'] or {}).get('type_code'))
        db.commit()
        return out

    @app.get('/api/v1/scenario-revisions/{rev_id}/affected/{index}')
    def affected_components(rev_id: str, index: int, u=Depends(actor), db: Session = Depends(get_db)):
        rev = db.get(ScenarioRevision, rev_id)
        if not rev:
            raise HTTPException(404, 'Scenario revision not found.')
        scenario_owned(db, u, rev.scenario_id)
        if not 0 <= index < len(rev.interventions):
            raise HTTPException(404, 'Intervention not found in this revision.')
        return engine.affected(db.get(Network, rev.effective_network_id).payload, rev.interventions[index]['diff'])


# ------------------------------------------------------------------ comparison

class ComparisonDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    baseline_run_id: str
    scenario_run_ids: list[str] = Field(min_length=1, max_length=4)


def register_comparison_routes(app, actor, owned, audit, store, font_dir):
    import json
    from fastapi.responses import StreamingResponse
    from sqlalchemy import select
    from . import comparison as cmp
    from .models import Comparison, Run, Scenario, ScenarioRevision, Network, Load

    def comparison_view(c, full=True):
        value = {'id': c.id, 'project_id': c.project_id, 'baseline_run_id': c.baseline_run_id, 'scenario_run_ids': c.scenario_run_ids,
                 'created_at': c.created_at.isoformat(), 'manifest': c.manifest['inputs']}
        result = c.manifest['result']
        if full:
            value['result'] = result
        else:
            value['summary'] = {'baseline': result['baseline'], 'scenarios': [{k: s[k] for k in ['run_id', 'scenario_name', 'revision', 'summary', 'cost', 'asset_counts']} for s in result['scenarios']]}
        return value

    def run_fields(r):
        return {'id': r.id, 'state': r.state, 'project_id': r.project_id, 'scenario_revision_id': r.scenario_revision_id,
                'baseline_version_id': r.baseline_version_id, 'load_id': r.load_id, 'manifest': r.manifest}

    def owned_comparison(db, u, cid):
        c = db.get(Comparison, cid)
        if not c:
            raise HTTPException(404, 'Comparison not found.')
        owned(db, u, c.project_id)
        return c

    @app.post('/api/v1/projects/{pid}/comparisons', status_code=201)
    def create_comparison(pid: str, data: ComparisonDraft, u=Depends(actor), db: Session = Depends(get_db)):
        owned(db, u, pid)
        ids = [data.baseline_run_id] + data.scenario_run_ids
        runs = {r.id: r for r in db.scalars(select(Run).where(Run.id.in_(ids), Run.project_id == pid))}
        missing = [i for i in ids if i not in runs]
        if missing:
            raise HTTPException(404, 'Run not found in this project: ' + ', '.join(m[:8] for m in missing))
        base, scen = runs[data.baseline_run_id], [runs[i] for i in data.scenario_run_ids]
        reasons = cmp.compatibility(run_fields(base), [run_fields(r) for r in scen])
        if reasons:
            raise HTTPException(409, {'message': 'These runs cannot be compared.', 'reasons': reasons})
        read = lambda r: json.loads((store / r.result_key).read_text())
        network, load = db.get(Network, base.network_id), db.get(Load, base.load_id)
        kinds = {}
        for r in scen + [base]:  # baseline last, so existing assets keep their baseline kind
            kinds.update({f['properties']['id']: f['properties']['kind'] for f in db.get(Network, r.network_id).payload['features']})
        info = []
        for r in scen:
            rev = db.get(ScenarioRevision, r.scenario_revision_id)
            sc = db.get(Scenario, rev.scenario_id)
            costs = [i['cost'] for i in rev.interventions if i['cost']['cost_basis'] != 'not_applicable']
            available = bool(costs) and all(c['available'] for c in costs)
            info.append({'run_id': r.id, 'scenario_id': sc.id, 'scenario_name': sc.name, 'revision': rev.revision,
                         'interventions': [{k: i[k] for k in ['type_code', 'targets', 'params']} for i in rev.interventions],
                         'total_cost': {'available': available, 'total': sum(c['total'] for c in costs) if available else None,
                                        'currency': costs[0]['currency'] if costs else None, 'cost_year': costs[0]['cost_year'] if costs else None}})
        result = cmp.compare(read(base), [read(r) for r in scen], info, kinds)
        inputs = {'policy': cmp.POLICY, 'baseline_run_id': base.id, 'scenario_run_ids': [r.id for r in scen],
                  'baseline_network_id': network.id, 'baseline_network_version': network.version, 'baseline_network_digest': network.digest,
                  'load_id': load.id, 'load_name': load.name, 'load_revision': load.revision, 'load_hash': base.manifest.get('load_hash'),
                  'metric_policy': base.manifest.get('metric_policy'),
                  'scenario_revisions': [{'run_id': r.id, 'revision_id': r.scenario_revision_id, 'content_hash': r.manifest.get('scenario', {}).get('content_hash'),
                                          'network_hash': r.manifest.get('network_hash'), 'artifact_sha256': r.manifest.get('artifact_sha256')} for r in scen],
                  'baseline_artifact_sha256': base.manifest.get('artifact_sha256')}
        c = Comparison(project_id=pid, baseline_run_id=base.id, scenario_run_ids=[r.id for r in scen], manifest={'inputs': inputs, 'result': result})
        db.add(c)
        db.flush()
        audit(db, u, 'comparison.created', pid, comparison_id=c.id, runs=len(scen))
        db.commit()
        return comparison_view(c)

    @app.get('/api/v1/projects/{pid}/comparisons')
    def list_comparisons(pid: str, u=Depends(actor), db: Session = Depends(get_db)):
        owned(db, u, pid)
        rows = db.scalars(select(Comparison).where(Comparison.project_id == pid).order_by(Comparison.created_at.desc()))
        return [comparison_view(c, full=False) for c in rows]

    @app.get('/api/v1/comparisons/{cid}')
    def get_comparison(cid: str, u=Depends(actor), db: Session = Depends(get_db)):
        return comparison_view(owned_comparison(db, u, cid))

    @app.get('/api/v1/comparisons/{cid}/report')
    def comparison_report(cid: str, u=Depends(actor), db: Session = Depends(get_db)):
        c = owned_comparison(db, u, cid)
        project = owned(db, u, c.project_id)
        stream = cmp.pdf(comparison_view(c), project.name, font_dir)
        return StreamingResponse(stream, media_type='application/pdf',
                                 headers={'Content-Disposition': f'attachment; filename="Gauge_Comparison_{cid[:8]}.pdf"'})


# ------------------------------------------------------------------ AI explanation (FR-25)

def register_assistant_routes(app, actor, owned, audit, store):
    import json
    from . import assistant as ai
    from .models import Run, Network

    @app.get('/api/v1/assistant/status')
    def assistant_status(u=Depends(actor)):
        return ai.status()

    @app.post('/api/v1/runs/{rid}/explain')
    def explain(rid: str, data: ExplainQuestion, u=Depends(actor), db: Session = Depends(get_db)):
        run = db.get(Run, rid)
        if not run:
            raise HTTPException(404, 'Run not found.')
        owned(db, u, run.project_id)
        if run.state != 'SUCCEEDED' or not run.result_key:
            raise HTTPException(409, 'Explanations need a successful run with stored results.')
        result = json.loads((store / run.result_key).read_text())
        kinds = {f['properties']['id']: f['properties']['kind'] for f in db.get(Network, run.network_id).payload['features']}
        facts = ai.run_facts(run, result, kinds)
        source, answer, rejected = 'ai', None, []
        try:
            reply = ai.chat(ai.explain_messages(data.question, facts))
            answer = str(reply.get('answer') or '').strip()[:2000] if isinstance(reply, dict) else ''
            rejected = ai.unsupported_numbers(answer, facts, data.question) if answer else ['empty']
        except ai.AssistantUnavailable as exc:
            raise HTTPException(503, str(exc))
        if not answer or rejected:
            # BR-5 / FR-25: never pass on a number that is not a stored value.
            source, answer = 'stored-values', ai.fallback_answer(facts)
        audit(db, u, 'ai.explanation', run.project_id, run_id=rid, source=source)
        db.commit()
        return {'answer': answer, 'run_id': rid, 'source': source, 'facts': facts,
                'note': 'Simulated estimate from the stored run. Not a safety certification.'}
