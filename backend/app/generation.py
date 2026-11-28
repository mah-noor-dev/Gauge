"""SWMManywhere adapter, FR-08. All synthesis runs in a child process."""
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
from importlib.metadata import version

from pyproj import CRS
from shapely.geometry import shape

from . import domain
from .swmm_input import parse_swmm, georeference, sections, render_sections

STREETCOVER_POLICY = 'Missing OSM lane tags use SWMManywhere defaults: 1 lane for drive roads, 0 for other network types. Road widths and imperviousness remain estimated.'


@contextmanager
def streetcover_compatibility():
    """Honor 0.2.4's existing optional-lane calculation without bypassing geometry.

    The function already uses data.get('lanes', 1), but its declared contract
    rejects an entire area if no road has a lane tag. Scope the correction to
    this generation call; source tags and calculation remain untouched.
    """
    from swmmanywhere.graph_utilities import graphfcns
    if version('swmmanywhere') != '0.2.4':
        raise ValueError('Review the streetcover compatibility adapter before changing SWMManywhere version.')
    function = graphfcns['calculate_streetcover']
    required = function.required_edge_attributes
    function.required_edge_attributes = [name for name in required if name != 'lanes']
    try:
        yield
    finally:
        function.required_edge_attributes = required


def make_config(boundary, base_dir, project):
    from .domain import GEOD
    bounds = list(shape(boundary).bounds)
    rectangle = {'type':'Polygon','coordinates':[[[bounds[0],bounds[1]], [bounds[2],bounds[1]], [bounds[2],bounds[3]], [bounds[0],bounds[3]], [bounds[0],bounds[1]]]]}
    bbox_area = abs(GEOD.geometry_area_perimeter(shape(rectangle))[0])
    if not 1 <= bbox_area <= 5_000_000:
        raise ValueError('The generation bounding rectangle must be between 1 m² and 5 km². Select a more compact area.')
    # Python API requires Path in the pinned 0.2.4 version; no client-supplied YAML or paths.
    return {'base_dir':Path(base_dir), 'project':project, 'bbox':bounds, 'run_model':False}


def generated_input(text):
    """Replace a generator's private precipitation FILE with explicit zero rain.

    The accepted model is then driven only by the user's saved Gauge load.
    The original generator input remains in its private run directory.
    """
    s = sections(text, allow_external=True)
    options = {r[0].upper():r[1] for r in s['OPTIONS'] if len(r)>1}
    gages = {row[1] for row in s.get('SUBCATCHMENTS',[])}
    name = 'GAUGE_GENERATED_ZERO_RAIN'
    if any(r and r[0]==name for r in s.get('TIMESERIES',[])):
        raise ValueError('Generated time series ID collides with Gauge metadata.')
    s['RAINGAGES'] = [[gage,'INTENSITY','00:05',1,'TIMESERIES',name] for gage in sorted(gages)]
    s['TIMESERIES'] = [*s.get('TIMESERIES',[]), [name, options.get('START_DATE','01/01/2000'), options.get('START_TIME','00:00:00'),0]]
    return render_sections(s)


def convert_generated(model_path, boundary, generator_version, source_crs=None):
    """Convert actual generator output. No synthetic success or fallback network."""
    import geopandas as gpd
    model_path = Path(model_path)
    if not source_crs:
        candidates = sorted(model_path.parent.glob('nodes.*'))
        for path in candidates:
            try:
                frame = gpd.read_parquet(path) if path.suffix in ['.parquet','.geoparquet'] else gpd.read_file(path)
                if frame.crs:
                    source_crs = CRS(frame.crs).to_string()
                    break
            except Exception:
                continue
    if not source_crs:
        raise ValueError('Generator output has no resolvable node CRS. No geographical position has been assumed.')
    original = model_path.read_bytes()
    prepared = generated_input(original.decode('utf-8-sig'))
    from .swmm_check import verify_input
    verify_input(prepared)
    native, _ = parse_swmm(prepared.encode())
    native = georeference(native, source_crs, 'source_crs', boundary)
    native['gauge_model']['generator'] = {'name':'SWMManywhere','version':generator_version,
        'original_input_sha256':hashlib.sha256(original).hexdigest(),
        'default_rainfall_policy':'generator file rain removed; saved user load is required',
        'infrastructure_quality':'Estimated', 'source_crs':source_crs}
    return native


def generate(boundary, workdir):
    from swmmanywhere.swmmanywhere import swmmanywhere
    from swmmanywhere.logging import set_verbose
    set_verbose(True)
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    config = make_config(boundary, workdir, 'generated')
    with streetcover_compatibility():
        model_path, _ = swmmanywhere(config)
    native = convert_generated(model_path, boundary, version('swmmanywhere'))
    native['gauge_model']['generator']['streetcover_policy'] = STREETCOVER_POLICY
    files=[]
    for path in sorted(workdir.rglob('*')):
        if not path.is_file() or path.name in ['result.json','request.json','worker.log']:
            continue
        digest=hashlib.sha256()
        with path.open('rb') as handle:
            while chunk:=handle.read(1024*1024):
                digest.update(chunk)
        files.append({'name':str(path.relative_to(workdir)), 'size_bytes':path.stat().st_size, 'sha256':digest.hexdigest()})
    return {'network':native, 'manifest':{'generator':'SWMManywhere','version':version('swmmanywhere'),
        'bbox':config['bbox'], 'run_model':False, 'input_sources':['OpenStreetMap streets/waterways','NASADEM elevation','global building footprints'],
        'source_quality':'Open data coverage and estimated hydraulic parameters require review',
        'streetcover_policy':STREETCOVER_POLICY, 'files':files}}


def main():
    import sys
    request = json.loads(Path(sys.argv[1]).read_text())
    result = generate(request['boundary'], Path(sys.argv[2]))
    Path(sys.argv[3]).write_text(json.dumps(result,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
