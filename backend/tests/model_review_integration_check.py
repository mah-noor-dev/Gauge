"""Real PostgreSQL/API/worker checks with an explicitly supplied private model.

Set GAUGE_MODEL_CHECK_DIR to a directory containing request.json and result.json.
Requires a disposable database and the usual integration-test mutation opt-in.
No downloaded or private model is committed to this repository.
"""
import json
import os
import time
import uuid
from pathlib import Path

import httpx
from sqlalchemy import text

from app import domain
from app.db_schema import upgrade_catchment_geometry
from app.models import engine


def main():
    if os.getenv('GAUGE_ALLOW_TEST_MUTATIONS')!='1' or not os.getenv('DATABASE_URL'):
        raise SystemExit('Disposable database and GAUGE_ALLOW_TEST_MUTATIONS=1 required.')
    source=Path(os.environ['GAUGE_MODEL_CHECK_DIR'])
    original=json.loads((source/'result.json').read_text())
    area=json.loads((source/'request.json').read_text())['boundary']
    checks=[]
    def check(name, condition):
        assert condition,name
        checks.append(name);print('PASS',name,flush=True)

    # Exercise the real existing-database migration, including nullable geometry.
    schema='migration_'+uuid.uuid4().hex[:12]
    with engine.begin() as db:
        db.execute(text(f'CREATE SCHEMA {schema}'))
        db.execute(text(f'SET LOCAL search_path TO {schema}, public'))
        db.execute(text('CREATE TABLE catchments (id integer,geom geometry(POLYGON,4326))'))
        db.execute(text("INSERT INTO catchments VALUES (1,ST_GeomFromText('POLYGON((0 0,0 1,1 1,1 0,0 0))',4326)),(2,NULL)"))
        before=db.scalar(text('SELECT ST_Area(geom) FROM catchments WHERE id=1'))
        upgrade_catchment_geometry(db);upgrade_catchment_geometry(db)
        check('Existing polygon migration preserves area and nulls',db.scalar(text('SELECT ST_Area(geom) FROM catchments WHERE id=1'))==before and db.scalar(text('SELECT geom IS NULL FROM catchments WHERE id=2')))
        check('Migration creates multipart type',db.scalar(text('SELECT ST_GeometryType(geom) FROM catchments WHERE id=1'))=='ST_MultiPolygon')
        db.execute(text('SET LOCAL search_path TO public'))
        db.execute(text(f'DROP SCHEMA {schema} CASCADE'))

    base=os.environ['GAUGE_TEST_API']
    with httpx.Client(base_url=base+'/api/v1',trust_env=False,timeout=60) as a, httpx.Client(base_url=base+'/api/v1',trust_env=False,timeout=60) as b, httpx.Client(base_url=base,headers={'X-Worker-Token':os.environ['GAUGE_WORKER_TOKEN']},trust_env=False,timeout=60) as worker:
        for client in [a,b]:
            credentials={'email':f'extent-{uuid.uuid4().hex[:12]}@example.org','password':'Extent-test-only-2026'}
            assert client.post('/auth/register',json={'name':'Extent reviewer',**credentials}).status_code==201
            login=client.post('/auth/login',json=credentials)
            client.headers['X-CSRF-Token']=login.json()['csrf_token']
        pid=a.post('/projects',json={'name':'Private generated model review'}).json()['id']
        assert a.put(f'/projects/{pid}/area',json={'geometry':area}).status_code==200
        def publish():
            job=a.post(f'/projects/{pid}/generation',json={'name':'Actual generated model review','acknowledge_estimated':True}).json()
            lease=worker.post('/api/internal/generation/claim').json()['job']
            assert lease['id']==job['id']
            response=worker.post(f"/api/internal/generation/{job['id']}/complete",json={'attempt':lease['attempt'],'state':'SUCCEEDED','result':original})
            assert response.status_code==200,response.text
            nid=response.json()['network_id'];assert nid,response.text
            return a.get('/networks/'+nid).json()
        draft=publish();nid=draft['id'];url=f'/networks/{nid}/extent-review'
        check('Original model remains blocked before review',bool(draft['validation']['errors']))
        check('Owner isolation covers preview',b.get(url).status_code==404)
        response=a.get(url);assert response.status_code==200,response.text
        preview=response.json()
        check('Actual generated model preview resolves blocking errors',not preview['validation']['errors'])
        check('Preview retains exact original hydraulic input',preview['network']['gauge_model']['input_text']==original['network']['gauge_model']['input_text'])
        check('Preview preserves original infrastructure counts',preview['validation']['counts']==draft['validation']['counts'])
        check('Preview repairs all eighteen map shapes',preview['repairs']==18)
        check('Preview is read only',a.get('/networks/'+nid).json()['digest']==draft['digest'] and a.get(f'/projects/{pid}').json()['boundary']==area)
        body={'proposal_digest':preview['proposal_digest'],'acknowledge_extent_change':True}
        check('Owner isolation covers apply',b.post(url,json=body).status_code==404)
        check('Explicit extent acknowledgement required',a.post(url,json={**body,'acknowledge_extent_change':False}).status_code==422)
        check('Stale preview rejected',a.post(url,json={**body,'proposal_digest':'0'*64}).status_code==409)
        updated=a.post(url,json=body);assert updated.status_code==200,updated.text
        reviewed=updated.json()['network']
        check('Reviewed extent is applied with no implicit acceptance',reviewed['status']=='DRAFT' and not reviewed['validation']['errors'])
        check('Applied area covers the complete model',abs(updated.json()['project']['area_m2']-preview['area_m2'])<1e-6)
        check('Hydraulic input survives persisted review',reviewed['geojson']['gauge_model']['input_text']==original['network']['gauge_model']['input_text'])
        check('Repeat stale apply rejected',a.post(url,json=body).status_code==409)
        accepted=a.post(f'/networks/{nid}/accept',json={'digest':reviewed['digest'],'acknowledge_warnings':True})
        assert accepted.status_code==200,accepted.text
        check('Reviewed model is accepted normally',accepted.json()['status']=='ACCEPTED')
        with engine.connect() as db:
            count=db.execute(text('SELECT COUNT(*),COUNT(*) FILTER (WHERE NOT ST_IsValid(geom)) FROM catchments WHERE network_id=:nid'),{'nid':nid}).one()
            check('All catchments persist as valid PostGIS geometry',count[0]==preview['validation']['counts']['catchments'] and count[1]==0)
        check('Accepted network cannot be revised',a.get(url).status_code==409)
        another=publish()
        p=a.get(f"/networks/{another['id']}/extent-review").json()
        check('Accepted baseline pins the project boundary',a.post(f"/networks/{another['id']}/extent-review",json={'proposal_digest':p['proposal_digest'],'acknowledge_extent_change':True}).status_code==409)
        saved=a.post(f'/projects/{pid}/loads',json={'name':'Verification rainfall, not an observed storm','network_id':nid,'duration_s':1800,'rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':25,'duration_s':900}})
        assert saved.status_code==201,saved.text
        run=a.post(f'/projects/{pid}/runs',json={'network_id':nid,'load_id':saved.json()['id']}).json()
        deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            state=a.get('/runs/'+run['id']).json()
            if state['state'] in ['SUCCEEDED','FAILED']:break
            time.sleep(.3)
        check('Reviewed Lahore model completes real worker simulation',state['state']=='SUCCEEDED')
        result=a.get('/runs/'+run['id']+'/results').json()
        check('Routing continuity meets configured solver limit',abs(result['summary']['diagnostics']['routing_continuity_error_pct'])<=10)
        audit=a.get(f'/projects/{pid}/activity').json()
        check('Extent decision has an audit record',any(e['action']=='network.extent_reviewed' for e in audit))
        output=Path(os.environ['GAUGE_TEST_OUTPUT']);output.mkdir(parents=True,exist_ok=True)
        (output/'model_review_integration_results.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'map_repairs':preview['repairs'],'original_area_m2':preview['current_area_m2'],'reviewed_area_m2':preview['area_m2'],'simulation_summary':result['summary']},indent=2))
    print(f'{len(checks)} real model-review checks passed.',flush=True)


if __name__=='__main__':main()
