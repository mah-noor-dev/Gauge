import sys,subprocess
from pathlib import Path
from dotenv import load_dotenv
root=Path(__file__).resolve().parents[1]
load_dotenv(root/'.env')
raise SystemExit(subprocess.call([sys.executable,'-m','app.cli','create-admin'],cwd=root/'backend'))
