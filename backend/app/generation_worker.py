"""Generation supervisor: bounded child process, heartbeat and cancellation."""
import importlib.util
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import time

import httpx


def stop(process):
    if process.poll() is None:
        if os.name=='nt':
            subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True)
        else:
            os.killpg(process.pid,signal.SIGTERM)
        try:process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            if os.name!='nt':os.killpg(process.pid,signal.SIGKILL)
            else:process.kill()
            process.wait()


def main():
    if importlib.util.find_spec('swmmanywhere') is None:
        raise SystemExit('Install backend/requirements-generation.txt before starting the generation worker.')
    token=os.environ.get('GAUGE_WORKER_TOKEN','')
    if len(token)<24:raise SystemExit('Configure GAUGE_WORKER_TOKEN before starting this worker.')
    api=os.environ.get('GAUGE_API_URL','http://127.0.0.1:8000')
    base=Path(os.environ.get('GAUGE_GENERATION_DIR',os.environ.get('GAUGE_DATA_DIR','./data')+'/generation')).resolve()
    base.mkdir(parents=True,exist_ok=True)
    with httpx.Client(base_url=api,headers={'X-Worker-Token':token},timeout=30) as client:
        while True:
            try:
                response=client.post('/api/internal/generation/claim');response.raise_for_status()
                job=response.json()['job']
                if not job:time.sleep(3);continue
                directory=base/job['id']/job['attempt'];directory.mkdir(parents=True)
                request=directory/'request.json';result=directory/'result.json';log=directory/'worker.log'
                request.write_text(json.dumps({'boundary':job['boundary']}),encoding='utf-8')
                payload={'attempt':job['attempt'],'state':'FAILED','error':None}
                with log.open('wb') as output:
                    process=subprocess.Popen([sys.executable,'-m','app.generation',str(request),str(directory),str(result)],stdout=output,stderr=subprocess.STDOUT,start_new_session=os.name!='nt',creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0)
                    started=time.monotonic()
                    try:
                        while process.poll() is None:
                            r=client.post(f"/api/internal/generation/{job['id']}/progress",json={'attempt':job['attempt'],'stage':'Downloading sources and generating network'})
                            r.raise_for_status()
                            if r.json()['cancel']:
                                stop(process);payload['state']='CANCELLED';break
                            if time.monotonic()-started>1800 or log.stat().st_size>20*1024*1024:
                                stop(process);payload['error']='Generation exceeded its execution or diagnostic-output limit.';break
                            time.sleep(2)
                        if process.returncode==0 and payload['state']!='CANCELLED':
                            if not result.exists() or result.stat().st_size>60*1024*1024:
                                raise ValueError('Generator did not produce a bounded complete result.')
                            payload.update(state='SUCCEEDED',result=json.loads(result.read_text()))
                        elif not payload.get('error') and payload['state']!='CANCELLED':
                            payload['error']='Network generation could not complete. Review source availability, coverage and outfall assumptions. Diagnostic log is retained for the operator.'
                    finally:
                        stop(process)
                r=client.post(f"/api/internal/generation/{job['id']}/complete",json=payload);r.raise_for_status()
            except KeyboardInterrupt:
                return
            except Exception as exc:
                print('Generation worker:',type(exc).__name__,str(exc)[:250],flush=True)
                time.sleep(3)


if __name__=='__main__':main()
