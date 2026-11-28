import os,subprocess,sys,time,urllib.request,webbrowser,importlib.util
from pathlib import Path
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'.env')
if not os.getenv('DATABASE_URL'):raise SystemExit('Configure DATABASE_URL in .env first. See README.md.')
if len(os.getenv('GAUGE_WORKER_TOKEN',''))<24 or 'REPLACE_' in os.getenv('GAUGE_WORKER_TOKEN',''):raise SystemExit('GAUGE_WORKER_TOKEN must contain at least 24 random characters; replace the example placeholder.')
if not (ROOT/'frontend/dist/index.html').exists():raise SystemExit('Built frontend is missing. Run npm ci and npm run build in frontend/.')
env=os.environ.copy();env['PYTHONUNBUFFERED']='1'
# Strip foreign PostGIS/QGIS data paths from these bundled-wheel subprocesses.
gauge_rasterio_spec=importlib.util.find_spec('rasterio')
if os.name=='nt' and gauge_rasterio_spec and gauge_rasterio_spec.origin and (Path(gauge_rasterio_spec.origin).parent/'proj_data/proj.db').is_file():
 for gauge_geo_key in ('PROJ_DATA','PROJ_LIB','GDAL_DATA','GDAL_DRIVER_PATH'):
  env.pop(gauge_geo_key,None)
env['GAUGE_API_URL']='http://127.0.0.1:8080'
subprocess.run([sys.executable,'-m','app.cli','init-db'],cwd=ROOT/'backend',env=env,check=True)
processes=[]
try:
 processes.append(subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8080'],cwd=ROOT/'backend',env=env))
 processes.append(subprocess.Popen([sys.executable,'-m','app.worker'],cwd=ROOT/'backend',env=env))
 if importlib.util.find_spec('swmmanywhere') is not None:
  processes.append(subprocess.Popen([sys.executable,'-m','app.generation_worker'],cwd=ROOT/'backend',env=env))
 else:print('Network generation unavailable: install backend/requirements-generation.txt to enable it.',flush=True)
 for _ in range(50):
  if any(p.poll() is not None for p in processes):raise SystemExit('A service stopped during startup. Check the error above.')
  try:
   with urllib.request.urlopen('http://127.0.0.1:8080/api/v1/health',timeout=1):break
  except Exception:time.sleep(.2)
 else:raise SystemExit('API did not become ready. Check PostgreSQL and port 8080.')
 print('\nGauge is running at http://localhost:8080. Keep this window open. Press Ctrl+C to stop.\n',flush=True)
 webbrowser.open('http://localhost:8080')
 while True:
  if any(p.poll() is not None for p in processes):raise SystemExit('A service stopped. Review the error above.')
  time.sleep(1)
except KeyboardInterrupt:print('\nStopping Gauge...')
finally:
 for p in reversed(processes):
  p.terminate()
  try:p.wait(timeout=8)
  except subprocess.TimeoutExpired:p.kill()
