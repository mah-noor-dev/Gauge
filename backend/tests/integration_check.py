"""Exercises real HTTP API + PostgreSQL/PostGIS + a separate PySWMM worker.
Run against an isolated, freshly initialized test database, never production.
"""
import json,os,time,uuid,sys
from pathlib import Path
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def main():
    if os.getenv('GAUGE_ALLOW_TEST_MUTATIONS')!='1' or not os.getenv('DATABASE_URL'):
        raise SystemExit('Use an isolated test database/API and explicitly set GAUGE_ALLOW_TEST_MUTATIONS=1 plus DATABASE_URL. This suite creates and mutates test records.')
    base=os.getenv('GAUGE_TEST_API','http://127.0.0.1:8000')+'/api/v1'
    fixtures=Path(__file__).resolve().parents[2]/'examples';checks=[]
    def check(name,condition):
        assert condition,name
        checks.append(name);print('PASS',name,flush=True)
    with httpx.Client(base_url=base,trust_env=False,timeout=30) as a,httpx.Client(base_url=base,trust_env=False,timeout=30) as b:
        check('PostGIS health',a.get('/health').json().get('status')=='ok')
        address=f'test-{uuid.uuid4().hex[:12]}@example.org';cred={'email':address,'password':'Gauge-test-only-2026'}
        check('Registration',a.post('/auth/register',json={'name':'Integration tester',**cred}).status_code==201)
        response=a.post('/auth/login',json=cred);check('Login',response.status_code==200);a.headers['X-CSRF-Token']=response.json()['csrf_token']
        p=a.post('/projects',json={'name':'Integration assessment','description':'Synthetic test inputs; not surveyed.'}).json();pid=p['id']
        check('Project creation and persistence',a.get('/projects/'+pid).json()['name']=='Integration assessment')
        renamed=a.patch('/projects/'+pid,json={'name':'Integration assessment revised','description':'Synthetic test inputs; not surveyed.'})
        check('Project rename persists',renamed.status_code==200 and a.get('/projects/'+pid).json()['name'].endswith('revised'))
        area=json.loads((fixtures/'study_area.geojson').read_text());p=a.put(f'/projects/{pid}/area',json={'geometry':area,'crs':'EPSG:4326'}).json()
        check('Metric PostGIS study area',0<p['area_m2']<5_000_000)
        check('Oversized study area rejection',a.put(f'/projects/{pid}/area',json={'geometry':{'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1],[0,1],[0,0]]]},'crs':'EPSG:4326'}).status_code==422)
        def import_file(name):
            up=a.post(f'/projects/{pid}/uploads',files={'file':(name,(fixtures/name).read_bytes(),'application/geo+json')});assert up.status_code==201,up.text
            r=a.post(f'/projects/{pid}/networks/validate',json={'artifact_id':up.json()['artifact_id'],'source_note':'Synthetic engineering test network; not surveyed; assumed common vertical datum.'});assert r.status_code==201,r.text;return r.json()
        invalid=import_file('invalid_network.geojson');check('Invalid import produces blocking errors',len(invalid['validation']['errors'])>=2)
        check('Invalid version cannot be accepted',a.post('/networks/'+invalid['id']+'/accept',json={'acknowledge_warnings':True,'digest':invalid['digest']}).status_code==422)
        n=import_file('reference_network.geojson');check('Valid import passes validation',not n['validation']['errors'])
        check('Warnings require acknowledgement',a.post('/networks/'+n['id']+'/accept',json={'acknowledge_warnings':False,'digest':n['digest']}).status_code==422)
        accepted=a.post('/networks/'+n['id']+'/accept',json={'acknowledge_warnings':True,'digest':n['digest']});check('Network acceptance',accepted.status_code==200);n=accepted.json()
        check('Boundary frozen after accepted network',a.put(f'/projects/{pid}/area',json={'geometry':area}).status_code==409)
        bad={'name':'Invalid storm','network_id':n['id'],'duration_s':3600,'rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':-1,'duration_s':1800}}
        check('Negative rainfall rejected',a.post(f'/projects/{pid}/loads',json=bad).status_code==422)
        payload={**bad,'name':'Verified storm','rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':25,'duration_s':1800}}
        saved=a.post(f'/projects/{pid}/loads',json=payload);check('Rainfall load saved',saved.status_code==201);load=saved.json()
        check('Saved load reopens',a.get(f'/projects/{pid}/loads').json()[0]['digest']==load['digest'])
        inflow=a.post(f'/projects/{pid}/loads',json={'name':'Volume check','network_id':n['id'],'duration_s':3600,'rainfall':None,'point_inflows':[{'target_node_id':'J1','mode':'volume','volume_m3':300,'duration_s':1800,'unit':'m³'}]}).json()
        check('Volume converts to flow',abs(inflow['payload']['point_inflows'][0]['flow_m3_s']-1/6)<1e-9)
        other={'email':f'other-{uuid.uuid4().hex[:12]}@example.org','password':'Gauge-test-only-2026'}
        b.post('/auth/register',json={'name':'Other tester',**other});login=b.post('/auth/login',json=other);b.headers['X-CSRF-Token']=login.json()['csrf_token']
        check('Project ownership isolation',b.get('/projects/'+pid).status_code==404)
        check('Network ownership isolation',b.get('/networks/'+n['id']).status_code==404)
        check('Admin access isolation',a.get('/admin/users').status_code==403)
        # Test provisioning uses the isolated database directly, as the CLI would;
        # registration itself never accepts an administrator role.
        from app.models import SessionLocal,User
        from sqlalchemy import select
        with SessionLocal() as db:
            owner=db.scalar(select(User).where(User.email==address));owner.role='Admin';db.commit()
        check('Admin account listing',a.get('/admin/users').status_code==200)
        account=a.get('/auth/me').json();a.headers['X-CSRF-Token']=account['csrf_token']
        check('Last active administrator protection',a.patch('/admin/users/'+account['user']['id'],json={'role':'User','active':True}).status_code==409)
        others=a.get('/admin/users').json();other_id=next(x['id'] for x in others if x['email']==other['email'])
        a.patch('/admin/users/'+other_id,json={'role':'User','active':False})
        check('Deactivation invalidates existing sessions',b.get('/projects').status_code==401)
        check('Administrator can reactivate an account',a.patch('/admin/users/'+other_id,json={'role':'User','active':True}).status_code==200 and b.get('/projects').status_code==200)
        lock_cred={'email':f'lock-{uuid.uuid4().hex[:12]}@example.org','password':'Gauge-test-only-2026'}
        b.post('/auth/register',json={'name':'Lockout tester',**lock_cred})
        for _ in range(5):b.post('/auth/login',json={**lock_cred,'password':'Wrong-password-2026'})
        check('Five failed logins enforce account lockout',b.post('/auth/login',json=lock_cred).status_code==401)
        csrf=a.headers.pop('X-CSRF-Token');check('CSRF enforcement',a.post('/projects',json={'name':'Must fail'}).status_code==403);a.headers['X-CSRF-Token']=csrf
        def run(load_id):
            r=a.post(f'/projects/{pid}/runs',json={'network_id':n['id'],'load_id':load_id});assert r.status_code==202,r.text
            rid=r.json()['id'];deadline=time.monotonic()+120
            while time.monotonic()<deadline:
                r=a.get('/runs/'+rid).json()
                if r['state'] in ['SUCCEEDED','FAILED','CANCELLED']:break
                time.sleep(.5)
            assert r['state']=='SUCCEEDED',r
            return rid,a.get(f'/runs/{rid}/results').json()
        rid,res=run(load['id']);check('Separate worker completes real SWMM rainfall run',bool(res.get('solver',{}).get('engine')))
        check('Run result contains genuine variable time series',len(res['series']['J1'])>5 and max(v['depth_m'] for v in res['series']['J1'])>0)
        check('Continuity diagnostics retained','routing_continuity_error_pct' in res['summary']['diagnostics'])
        pdf=a.get(f'/runs/{rid}/report');check('Capacity PDF export',pdf.status_code==200 and pdf.content.startswith(b'%PDF'))
        output=Path(os.getenv('GAUGE_TEST_OUTPUT','/tmp'));output.mkdir(exist_ok=True,parents=True);(output/'verified_capacity_report.pdf').write_bytes(pdf.content)
        _,res2=run(inflow['id']);check('Different saved loads produce different hydraulic outputs',abs(res2['summary']['peak_depth_m']-res['summary']['peak_depth_m'])>1e-4)
        r=a.post(f'/projects/{pid}/runs',json={'network_id':n['id'],'load_id':load['id']}).json();a.post('/runs/'+r['id']+'/cancel');time.sleep(1);cancel=a.get('/runs/'+r['id']).json();check('Cancellation never publishes partial success',cancel['state'] in ['CANCELLED','CANCELLING'] and a.get('/runs/'+r['id']+'/results').status_code==409)
        export=a.get(f'/projects/{pid}/export');check('Project export retains versioned data',len(export.json()['loads'])==2)
        check('Project deletion removes active access',a.delete('/projects/'+pid).status_code==200 and a.get('/projects/'+pid).status_code==404)
        a.post('/auth/logout');check('Logout revokes session',a.get('/projects').status_code==401)
        (output/'integration_results.json').write_text(json.dumps({'checks':checks,'passed':len(checks),'network':n['validation']['counts'],'rainfall_summary':res['summary'],'inflow_summary':res2['summary']},indent=2))
    print(f'{len(checks)} integration checks passed.',flush=True)

if __name__=='__main__':main()
