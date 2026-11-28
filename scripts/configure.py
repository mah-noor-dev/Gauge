"""Local first-run provisioning. Admin credentials are prompted, never persisted."""
import getpass,os,re,secrets
from pathlib import Path
import psycopg
from psycopg import sql
from sqlalchemy.engine import URL

ROOT=Path(__file__).resolve().parents[1]
if (ROOT/'.env').exists():raise SystemExit('.env already exists. It was not overwritten.')
print('Gauge native setup. PostgreSQL 15+ and PostGIS 3 must already be installed.')
host=input('PostgreSQL host [127.0.0.1]: ').strip() or '127.0.0.1'
port=int(input('PostgreSQL port [5432]: ').strip() or '5432')
admin_user=input('PostgreSQL administrator [postgres]: ').strip() or 'postgres'
admin_password=getpass.getpass('PostgreSQL administrator password: ')
dbname=input('NEW database name [gauge]: ').strip() or 'gauge'
role=input('NEW application role [gauge_app]: ').strip() or 'gauge_app'
if not all(re.fullmatch('[a-z][a-z0-9_]{0,40}',x) for x in [dbname,role]):raise SystemExit('Use lowercase letters, digits and underscores in database and role names.')
secret=secrets.token_hex(24)
try:
 with psycopg.connect(host=host,port=port,dbname='postgres',user=admin_user,password=admin_password,autocommit=True) as conn:
    if conn.execute('SELECT 1 FROM pg_database WHERE datname=%s',(dbname,)).fetchone():raise SystemExit('Database already exists. Choose a new name; nothing was changed.')
    if conn.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(role,)).fetchone():raise SystemExit('Role already exists. Choose a new role name; nothing was changed.')
    conn.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(role),sql.Literal(secret)))
    conn.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(dbname),sql.Identifier(role)))
 with psycopg.connect(host=host,port=port,dbname=dbname,user=admin_user,password=admin_password,autocommit=True) as conn:
    conn.execute('CREATE EXTENSION IF NOT EXISTS postgis')
except psycopg.Error as exc:
 print(f'Database setup failed ({type(exc).__name__}). Ensure PostgreSQL is running and PostGIS is installed. If a database or role was created before failure, choose fresh names on retry.')
 raise SystemExit(1)
url=URL.create('postgresql+psycopg',username=role,password=secret,host=host,port=port,database=dbname).render_as_string(hide_password=False)
content=f'DATABASE_URL={url}\nGAUGE_WORKER_TOKEN={secrets.token_hex(32)}\nGAUGE_API_URL=http://127.0.0.1:8080\nGAUGE_DATA_DIR=../data\nCOOKIE_SECURE=false\nPUBLIC_ORIGIN=http://localhost:8080\n'
(ROOT/'.env').write_text(content,encoding='utf-8')
try:os.chmod(ROOT/'.env',0o600)
except OSError:pass
print('Dedicated database, role and private configuration created. Administrator password was not saved.')
