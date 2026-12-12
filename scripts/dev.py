"""Development orchestrator. A preconfigured real PostgreSQL/PostGIS is required."""
import os,subprocess,sys,time,importlib.util
from pathlib import Path
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[1];load_dotenv(ROOT/'.env')
if not os.getenv('DATABASE_URL'):raise SystemExit('Set DATABASE_URL in .env before starting development services.')
env=os.environ.copy();env['GAUGE_API_URL']='http://127.0.0.1:8000'
subprocess.run([sys.executable,'-m','app.cli','init-db'],env=env,cwd=ROOT/'backend',check=True)
processes=[]
try:
 for args,cwd in [([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000'],ROOT/'backend'),([sys.executable,'-m','app.worker'],ROOT/'backend'),(['npm.cmd' if os.name=='nt' else 'npm','run','dev','--',*sys.argv[1:]],ROOT/'frontend')]:
  processes.append(subprocess.Popen(args,cwd=cwd,env=env))
 if importlib.util.find_spec('swmmanywhere') is not None:
  processes.append(subprocess.Popen([sys.executable,'-m','app.generation_worker'],cwd=ROOT/'backend',env=env))
 while all(p.poll() is None for p in processes):time.sleep(.5)
finally:
 for p in reversed(processes):
  p.terminate()
