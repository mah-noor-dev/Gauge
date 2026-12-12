"""Real DB/API contract checks. Generator completion is explicitly synthetic.

Uses the same isolated-service safeguards as integration_check.py. Run without
the generation worker, so leases/completion can be exercised deterministically.
The hydraulic simulation worker must be running.
"""
import json
import os
import time
import uuid
from datetime import timedelta
from pathlib import Path

import httpx

from app import domain
from app.models import GenerationJob, SessionLocal, now
from app.solver import build_input


def main():
    if os.getenv('GAUGE_ALLOW_TEST_MUTATIONS')!='1' or not os.getenv('DATABASE_URL'):
        raise SystemExit('An isolated database and GAUGE_ALLOW_TEST_MUTATIONS=1 are required.')
    base = os.getenv('GAUGE_TEST_API','http://127.0.0.1:8000')
    fixtures = Path(__file__).resolve().parents[2]/'examples'
    area, _ = domain.boundary(json.loads((fixtures/'study_area.geojson').read_text()))
    network, _ = domain.validate_network(json.loads((fixtures/'reference_network.geojson').read_text()),{},area,'Synthetic reference; not surveyed.')
    load = domain.validate_load({'duration_s':1800,'point_inflows':[{'target_node_id':'J1','mode':'volume','volume_m3':300,'duration_s':900,'unit':'m³'}]},network)
    inp = build_input(network,load)
    checks=[]
    def check(name, condition):
        assert condition, name
        checks.append(name);print('PASS',name,flush=True)
    with httpx.Client(base_url=base+'/api/v1',trust_env=False,timeout=45) as a, httpx.Client(base_url=base,headers={'X-Worker-Token':os.environ['GAUGE_WORKER_TOKEN']},trust_env=False,timeout=45) as internal:
        cred={'email':f'generation-{uuid.uuid4().hex[:12]}@example.org','password':'Gauge-test-only-2026'}
        assert a.post('/auth/register',json={'name':'Generation tester',**cred}).status_code==201
        login=a.post('/auth/login',json=cred);a.headers['X-CSRF-Token']=login.json()['csrf_token']
        def project():
            pid=a.post('/projects',json={'name':'Generation contract checks'}).json()['id']
            assert a.put(f'/projects/{pid}/area',json={'geometry':area}).status_code==200
            return pid
        def queue(pid):
            r=a.post(f'/projects/{pid}/generation',json={'name':'Estimated contract case','acknowledge_estimated':True})
            assert r.status_code==202,r.text
            return r.json()
        def claim(jid):
            r=internal.post('/api/internal/generation/claim').json()['job']
            assert r['id']==jid
            return r['attempt']
        pid=project()
        check('Estimated acknowledgement enforced',a.post(f'/projects/{pid}/generation',json={'name':'Case','acknowledge_estimated':False}).status_code==422)
        job=queue(pid)
        check('Duplicate active generation rejected',a.post(f'/projects/{pid}/generation',json={'name':'Case','acknowledge_estimated':True}).status_code==409)
        check('Queued generation cancellation persists',a.post(f"/projects/{pid}/generation/{job['id']}/cancel").json()['state']=='CANCELLED')
        job=queue(pid);attempt=claim(job['id'])
        check('Generation claims one durable job',internal.post('/api/internal/generation/claim').json()['job'] is None)
        check('Wrong attempt cannot complete',internal.post(f"/api/internal/generation/{job['id']}/complete",json={'attempt':'wrong','state':'FAILED'}).status_code==409)
        a.post(f"/projects/{pid}/generation/{job['id']}/cancel")
        check('Running cancellation reaches worker',internal.post(f"/api/internal/generation/{job['id']}/progress",json={'attempt':attempt,'stage':'Working'}).json()['cancel'])
        finished=internal.post(f"/api/internal/generation/{job['id']}/complete",json={'attempt':attempt,'state':'SUCCEEDED','result':{}})
        check('Cancelled job cannot publish success',finished.json()['state']=='CANCELLED' and finished.json()['network_id'] is None)
        job=queue(pid);attempt=claim(job['id'])
        with SessionLocal() as db:
            item=db.get(GenerationJob,job['id']);item.heartbeat_at=now()-timedelta(seconds=100);db.commit()
        internal.post('/api/internal/generation/claim')
        check('Abandoned generation lease expires',a.get(f'/projects/{pid}/generation').json()[0]['state']=='FAILED')
        job=queue(pid);attempt=claim(job['id'])
        moved=json.loads(json.dumps(area))
        for point in moved['coordinates'][0]:point[0]+=.00001
        assert a.put(f'/projects/{pid}/area',json={'geometry':moved}).status_code==200
        result=internal.post(f"/api/internal/generation/{job['id']}/complete",json={'attempt':attempt,'state':'SUCCEEDED','result':{'network':{}}})
        check('Changed study area invalidates generated output',result.json()['state']=='FAILED' and result.json()['network_id'] is None)
        a.put(f'/projects/{pid}/area',json={'geometry':area})
        # Native import is a real engine-checked model, with a separate real worker run.
        upload=a.post(f'/projects/{pid}/uploads',files={'file':('model.inp',inp.encode(),'text/plain')})
        check('Native upload recognizes SWMM',upload.status_code==201 and upload.json()['native_swmm'])
        draft=a.post(f'/projects/{pid}/networks/validate',json={'artifact_id':upload.json()['artifact_id'],'source_note':'Synthetic native reference; source parameters retained.','source_crs':'EPSG:4326'}).json()
        check('Native network has no blocking errors',not draft['validation']['errors'])
        accepted=a.post(f"/networks/{draft['id']}/accept",json={'digest':draft['digest'],'acknowledge_warnings':True})
        check('Native spatial assets persist',accepted.status_code==200)
        nid=draft['id']
        saved=a.post(f'/projects/{pid}/loads',json={'name':'Native load','network_id':nid,'duration_s':1800,'point_inflows':[{'target_node_id':'N_J1','mode':'volume','volume_m3':300,'duration_s':900,'unit':'m³'}]}).json()
        run=a.post(f'/projects/{pid}/runs',json={'network_id':nid,'load_id':saved['id']}).json()
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            status=a.get('/runs/'+run['id']).json()
            if status['state'] in ['SUCCEEDED','FAILED']:break
            time.sleep(.3)
        check('Native model completes real worker simulation',status['state']=='SUCCEEDED')
        results=a.get(f"/runs/{run['id']}/results").json()
        check('Native results use canonical IDs and SI flow',abs(results['elements']['N_J1']['peak_flow_m3s']-1/3)<.01)
        from app.swmm_input import parse_swmm,georeference
        native,_=parse_swmm(inp.encode());native=georeference(native,'EPSG:4326','source_crs',area)
        native['gauge_model']['generator']={'name':'SWMManywhere','version':'synthetic-contract-only'}
        job=queue(pid);attempt=claim(job['id'])
        output=internal.post(f"/api/internal/generation/{job['id']}/complete",json={'attempt':attempt,'state':'SUCCEEDED','result':{'network':native,'manifest':{'fixture':True}}}).json()
        check('Generated output creates reviewable draft',output['state']=='SUCCEEDED' and a.get('/networks/'+output['network_id']).json()['status']=='DRAFT')
        check('Generated source remains Estimated',all(f['properties']['source_label']=='Estimated' for f in a.get('/networks/'+output['network_id']).json()['geojson']['features']))
        job=queue(pid);attempt=claim(job['id']);a.delete('/projects/'+pid)
        check('Project deletion cancels generation',internal.post(f"/api/internal/generation/{job['id']}/progress",json={'attempt':attempt,'stage':'Working'}).json()['cancel'])
        check('Internal queue requires authentication',a.post(base+'/api/internal/generation/claim').status_code==403)
    output=Path(os.getenv('GAUGE_TEST_OUTPUT','/tmp'));output.mkdir(parents=True,exist_ok=True)
    (output/'native_reference.inp').write_text(inp)
    (output/'generation_integration_results.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'generation_completion':'synthetic contract input; live source generation separately verified'},indent=2))
    print(f'{len(checks)} native/generation integration checks passed.',flush=True)


if __name__=='__main__':main()
