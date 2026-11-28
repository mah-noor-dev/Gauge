"""Real geospatial operations with a deliberately incompatible external proj.db."""
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[1]


def probe(code, env):
    return subprocess.run([sys.executable, '-c', code], cwd=BACKEND,
                          env=env, capture_output=True, text=True, timeout=30)


def test_windows_bootstrap_recovers_from_foreign_proj_database(tmp_path):
    rasterio = pytest.importorskip('rasterio')
    database = Path(rasterio.__file__).parent/'proj_data/proj.db'
    if not database.exists():
        pytest.skip('Bundled Rasterio wheel required for this regression.')
    foreign = tmp_path/'foreign-postgis'
    foreign.mkdir()
    shutil.copy2(database, foreign/'proj.db')
    with sqlite3.connect(foreign/'proj.db') as db:
        db.execute("UPDATE metadata SET value='2' WHERE key='DATABASE.LAYOUT.VERSION.MINOR'")
    env = os.environ.copy()
    env.update(PROJ_DATA=str(foreign), PROJ_LIB=str(foreign))
    operation = '''
from rasterio.crs import CRS
from rasterio.warp import calculate_default_transform
result=calculate_default_transform('EPSG:4326','EPSG:32643',10,10,74.273,31.469,74.279,31.474)
assert result[1]>0 and result[2]>0
from pyproj import Transformer
x,y=Transformer.from_crs(4326,32643,always_xy=True).transform(74.275,31.471)
assert 300000<x<600000 and 3400000<y<3600000
'''
    broken = probe(operation, env)
    assert broken.returncode != 0
    assert 'DATABASE.LAYOUT.VERSION.MINOR' in broken.stderr
    # Simulate the Windows bootstrap branch, then restore the real platform so
    # compiled Linux wheels can run. No geospatial library is imported before it.
    bootstrap = '''
import os,sys
original=sys.platform
sys.platform='win32'
import app
sys.platform=original
assert 'PROJ_DATA' not in os.environ and 'PROJ_LIB' not in os.environ
'''
    repaired = probe(bootstrap+operation, env)
    assert repaired.returncode == 0, repaired.stderr
    # The foreign database is never edited by Gauge's bootstrap.
    with sqlite3.connect(foreign/'proj.db') as db:
        assert db.execute("SELECT value FROM metadata WHERE key='DATABASE.LAYOUT.VERSION.MINOR'").fetchone()[0]=='2'


def test_linux_preserves_explicit_geospatial_configuration():
    if sys.platform=='win32':
        pytest.skip('Linux/system environment policy.')
    env=os.environ.copy()
    env.update(PROJ_DATA='/custom/proj',PROJ_LIB='/custom/legacy',GDAL_DATA='/custom/gdal')
    result=probe("import app,os; assert os.environ['PROJ_DATA']=='/custom/proj'; assert os.environ['GDAL_DATA']=='/custom/gdal'",env)
    assert result.returncode==0,result.stderr
