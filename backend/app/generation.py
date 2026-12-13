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


BUILDING_SOURCE = {'value': None}


def _overture_buildings(file_address, bbox):
    """SWMManywhere 0.2.4's Overture download with explicit network timeouts.

    The original scans the global Overture buildings release over S3 with the SDK
    defaults, which aborts on slow links ("Operation too slow").
    """
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    import pyarrow.parquet as pq
    from pyarrow import fs
    from swmmanywhere.prepare_data import _get_latest_s3_url
    region, url = _get_latest_s3_url()
    xmin, ymin, xmax, ymax = bbox
    keep = ((pc.field('bbox', 'xmin') < xmax) & (pc.field('bbox', 'xmax') > xmin)
            & (pc.field('bbox', 'ymin') < ymax) & (pc.field('bbox', 'ymax') > ymin))
    timeout = float(os.getenv('GAUGE_OVERTURE_TIMEOUT_S', '120'))
    dataset = ds.dataset(url, filesystem=fs.S3FileSystem(anonymous=True, region=region, connect_timeout=30, request_timeout=timeout))
    schema = dataset.schema.set(dataset.schema.get_field_index('geometry'),
                                dataset.schema.field('geometry').with_metadata({b'ARROW:extension:name': b'geoarrow.wkb'}))
    batches = (b for b in dataset.to_batches(filter=keep) if b.num_rows > 0)
    reader = pa.RecordBatchReader.from_batches(schema, batches)
    with pq.ParquetWriter(file_address, reader.schema) as writer:
        for batch in reader:
            writer.write_batch(batch)


def _osm_buildings(file_address, bbox):
    """Building footprints from OpenStreetMap for the same bounding box (lighter download)."""
    import geopandas as gpd
    import osmnx as ox
    try:
        found = ox.features_from_bbox(bbox=tuple(bbox), tags={'building': True})
        found = found[found.geometry.geom_type.isin(['Polygon', 'MultiPolygon'])]
    except Exception as exc:  # osmnx raises when an area has no building at all
        if 'No matching features' not in str(exc) and 'InsufficientResponse' not in type(exc).__name__:
            raise
        found = gpd.GeoDataFrame(geometry=[], crs='EPSG:4326')
    buildings = gpd.GeoDataFrame({'id': [str(i) for i in range(len(found))]}, geometry=list(found.geometry), crs='EPSG:4326')
    buildings.to_parquet(file_address)


@contextmanager
def building_source():
    """Overture first (wider coverage); on a network failure fall back to OSM footprints.

    GAUGE_BUILDING_SOURCE=osm skips Overture, =overture disables the fallback.
    The source used is recorded in the generation manifest.
    """
    from swmmanywhere import prepare_data
    original = prepare_data.download_buildings_bbox
    choice = os.getenv('GAUGE_BUILDING_SOURCE', 'auto').lower()

    def download(file_address, bbox):
        if choice != 'osm':
            try:
                _overture_buildings(file_address, bbox)
                BUILDING_SOURCE['value'] = 'Overture Maps buildings'
                return
            except OSError as exc:
                if choice == 'overture':
                    raise
                print(f'Overture building download failed ({exc.__class__.__name__}: {str(exc)[:200]}); using OpenStreetMap buildings.', flush=True)
                Path(file_address).unlink(missing_ok=True)
        _osm_buildings(file_address, bbox)
        BUILDING_SOURCE['value'] = 'OpenStreetMap buildings'

    prepare_data.download_buildings_bbox = download
    try:
        yield
    finally:
        prepare_data.download_buildings_bbox = original


@contextmanager
def river_compatibility():
    """An area without any OSM waterway is valid: return an empty river graph.

    SWMManywhere 0.2.4 already returns an empty graph for osmnx 1.x's ValueError,
    but osmnx 2.x raises InsufficientResponseError for the same situation.
    """
    import networkx as nx
    from swmmanywhere import prepare_data
    original = prepare_data.download_river

    def download(bbox):
        try:
            return original(bbox)
        except Exception as exc:
            if type(exc).__name__ == 'InsufficientResponseError' and 'No data elements' in str(exc):
                print('No waterway in the area; continuing with an empty river network.', flush=True)
                return nx.MultiDiGraph()
            raise

    prepare_data.download_river = download
    try:
        yield
    finally:
        prepare_data.download_river = original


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
    with streetcover_compatibility(), building_source(), river_compatibility():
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
        'bbox':config['bbox'], 'run_model':False, 'input_sources':['OpenStreetMap streets/waterways','NASADEM elevation',BUILDING_SOURCE['value'] or 'building footprints'],
        'source_quality':'Open data coverage and estimated hydraulic parameters require review',
        'streetcover_policy':STREETCOVER_POLICY, 'files':files}}


def main():
    import sys
    request = json.loads(Path(sys.argv[1]).read_text())
    result = generate(request['boundary'], Path(sys.argv[2]))
    Path(sys.argv[3]).write_text(json.dumps(result,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
