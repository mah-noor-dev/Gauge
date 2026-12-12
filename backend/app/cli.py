import argparse
import getpass
from pathlib import Path
from sqlalchemy import text,select
from .models import Base,engine,SessionLocal,User

def main():
    parser=argparse.ArgumentParser(description='Gauge database and account administration')
    parser.add_argument('command',choices=['init-db','create-admin'])
    parser.add_argument('--email');parser.add_argument('--name',default='Administrator')
    args=parser.parse_args()
    if args.command=='init-db':
        with engine.begin() as conn:
            conn.execute(text('CREATE EXTENSION IF NOT EXISTS postgis'))
            Base.metadata.create_all(conn)
            from .db_schema import upgrade_catchment_geometry,upgrade_scenarios
            upgrade_catchment_geometry(conn)
            upgrade_scenarios(conn)
            conn.execute(text('CREATE TABLE IF NOT EXISTS gauge_schema_versions (version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())'))
            conn.execute(text('INSERT INTO gauge_schema_versions(version) VALUES (1),(2),(3),(4) ON CONFLICT DO NOTHING'))
        from .catalogue import ensure_seed
        with SessionLocal() as db:
            seeded=ensure_seed(db);db.commit()
        print('Gauge schema version 4 ready (PostgreSQL/PostGIS).'+(' Intervention catalogue v1 seeded.' if seeded else ''))
    else:
        from .main import email,password
        address=email(args.email or input('Email: '));secret=getpass.getpass('New password (12+ characters): ')
        with SessionLocal() as db:
            u=db.scalar(select(User).where(User.email==address))
            if u:raise SystemExit('Account already exists. No role was changed.')
            db.add(User(name=args.name,email=address,password_hash=password(secret),role='Admin'));db.commit()
        print('Administrator account created.')

if __name__=='__main__':main()
