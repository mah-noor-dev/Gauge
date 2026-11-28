"""A separately supervised process; all job writes go through internal API contracts."""
import os
import time
import httpx
from .solver import execute,Cancelled

def main():
    token=os.getenv('GAUGE_WORKER_TOKEN','')
    if len(token)<24:raise SystemExit('Set a random GAUGE_WORKER_TOKEN of at least 24 characters in API and worker environments.')
    origin=os.getenv('GAUGE_API_URL','http://127.0.0.1:8000').rstrip('/')
    with httpx.Client(base_url=origin,headers={'X-Worker-Token':token},timeout=30,trust_env=False) as client:
        while True:
            try:
                response=client.post('/api/internal/claim');response.raise_for_status();job=response.json()['job']
                if not job:time.sleep(2);continue
                rid,attempt=job['id'],job['attempt']
                def progress(value):
                    r=client.post(f'/api/internal/runs/{rid}/progress',json={'attempt':attempt,'progress':min(value,1)})
                    r.raise_for_status();return r.json()['cancel']
                try:
                    result=execute(job['network'],job['load'],progress)
                    payload={'attempt':attempt,'state':'SUCCEEDED','result':result}
                except Cancelled:payload={'attempt':attempt,'state':'CANCELLED'}
                except Exception as e:payload={'attempt':attempt,'state':'FAILED','error':str(e)[:1500]}
                r=client.post(f'/api/internal/runs/{rid}/complete',json=payload);r.raise_for_status()
                print(f'Run {rid[:8]}: {r.json()["state"]}',flush=True)
            except httpx.HTTPError as exc:
                print(f'Worker API unavailable ({type(exc).__name__}); retrying.',flush=True);time.sleep(5)

if __name__=='__main__':main()
