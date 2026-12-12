"""Keep Windows PyPI wheels independent of machine-wide PostGIS/QGIS data.

Different wheels can ship different PROJ versions. Let each wheel find its own
database rather than forcing rasterio to use pyproj's (or PostGIS's) proj.db.
This must run before importing any geospatial extension.
"""
import importlib.util
import os
from pathlib import Path
import sys


def configure_geospatial_runtime():
    if sys.platform != 'win32':
        return
    bundled = False
    for package, relative in [
        ('rasterio', 'proj_data/proj.db'),
        ('pyproj', 'proj_dir/share/proj/proj.db'),
    ]:
        spec = importlib.util.find_spec(package)
        if spec and spec.origin and (Path(spec.origin).parent/relative).is_file():
            bundled = True
            break
    if not bundled:
        # Conda/system installations may genuinely need their configured paths.
        return
    for name in ('PROJ_DATA', 'PROJ_LIB', 'GDAL_DATA', 'GDAL_DRIVER_PATH'):
        os.environ.pop(name, None)
