import json
from pathlib import Path

import pytest

from app.domain import boundary, validate_network, validate_load, parse_upload
from app.solver import build_input, execute
from app.swmm_input import parse_swmm, georeference, sections, render_sections

FIX = Path(__file__).resolve().parents[2]/'examples'


@pytest.fixture
def original():
    area, _ = boundary(json.loads((FIX/'study_area.geojson').read_text()))
    net, report = validate_network(json.loads((FIX/'reference_network.geojson').read_text()), {}, area, 'Synthetic hydraulic reference input, not surveyed.')
    assert not report['errors']
    load = validate_load({'duration_s': 1800, 'point_inflows': [{'target_node_id': 'J1', 'mode': 'volume', 'unit': 'm³', 'volume_m3': 30000, 'duration_s': 900}]}, net)
    return area, net, load, build_input(net, load)


def ingest(text, area, crs='EPSG:4326', mode='source_crs'):
    native, _ = parse_swmm(text.encode())
    native = georeference(native, crs, mode, area)
    out, report = validate_network(native, {}, area, 'Native SWMM reference; source parameters preserved.')
    assert not report['errors'], report['errors']
    return out


def test_round_trip_preserves_input_and_hydraulic_results(original):
    area, net, load, text = original
    native = ingest(text, area)
    assert build_input(native, None) == text
    load_native = validate_load({'duration_s': 1800, 'point_inflows': [{'target_node_id': 'N_J1', 'mode': 'volume', 'unit': 'm³', 'volume_m3': 30000, 'duration_s': 900}]}, native)
    a, b = execute(net, load), execute(native, load_native)
    assert b['summary']['overflow_volume_m3'] == pytest.approx(a['summary']['overflow_volume_m3'], rel=1e-6)
    assert b['summary']['first_overflow_s'] == a['summary']['first_overflow_s']
    assert b['elements']['N_J1']['max_depth_m'] == pytest.approx(a['elements']['J1']['max_depth_m'], rel=1e-6)


def test_storage_and_lps_retained_and_converted_to_si(original):
    area, _, _, text = original
    s = sections(text)
    junction = s['JUNCTIONS'].pop(0)
    s['STORAGE'] = [[junction[0], junction[1], junction[2], 0, 'FUNCTIONAL', 0, 0, 1, 0]]
    s['OPTIONS'] = [[r[0], 'LPS'] if r[0] == 'FLOW_UNITS' else r for r in s['OPTIONS']]
    native = ingest(render_sections(s), area)
    assert next(f['properties']['kind'] for f in native['features'] if f['properties']['id']=='N_J1') == 'storage'
    load = validate_load({'duration_s': 1800, 'point_inflows': [{'target_node_id': 'N_J1', 'mode': 'volume', 'unit': 'm³', 'volume_m3': 300, 'duration_s': 900}]}, native)
    built = sections(build_input(native, load))
    assert built['STORAGE'] == [[str(v) for v in row] for row in s['STORAGE']]
    assert next(r for r in built['TIMESERIES'] if r[0].endswith('_IN0'))[-1] == str((300/900)/.001)
    result = execute(native, load)
    assert result['elements']['N_J1']['peak_flow_m3s'] == pytest.approx(1/3, rel=.02)


def test_projection_and_schematic_placement_do_not_change_lengths(original):
    from pyproj import Transformer
    area, _, _, text = original
    s = sections(text)
    tr = Transformer.from_crs(4326, 32643, always_xy=True)
    for name in ['COORDINATES', 'VERTICES', 'POLYGONS']:
        s[name] = [[r[0], *tr.transform(float(r[1]), float(r[2]))] for r in s.get(name, [])]
    native = ingest(render_sections(s), area, 'EPSG:32643')
    assert sections(build_input(native, None))['CONDUITS'] == s['CONDUITS']
    schematic = ingest(render_sections(s), area, mode='schematic_fit')
    assert schematic['gauge_model']['spatial_quality'].startswith('schematic')
    assert [f['properties'].get('length_m') for f in schematic['features']] == [f['properties'].get('length_m') for f in native['features']]


def test_external_files_and_unsupported_objects_rejected(original):
    _, _, _, text = original
    with pytest.raises(ValueError, match='external file'):
        parse_swmm((text+'\n[FILES]\nUSE RAINFALL private.dat\n').encode())
    with pytest.raises(ValueError, match='external file'):
        parse_swmm((text.replace('[TIMESERIES]', '[TIMESERIES]\nEV FILE "/etc/passwd"')).encode())
    with pytest.raises(ValueError, match='not supported'):
        parse_swmm((text+'\n[PUMPS]\nPU J1 J2 * ON\n').encode())


def test_source_namespace_collisions_are_not_lost(original):
    area, _, _, text = original
    s = sections(text)
    old = s['CONDUITS'][0][0]
    s['CONDUITS'][0][0] = 'J1'
    for name in ['XSECTIONS', 'VERTICES']:
        for row in s.get(name, []):
            if row[0] == old:
                row[0] = 'J1'
    native = ingest(render_sections(s), area)
    keys = {f['properties']['id'] for f in native['features']}
    assert {'N_J1', 'L_J1'} <= keys


def test_geojson_cannot_inject_native_solver_input():
    with pytest.raises(ValueError, match='only be created'):
        parse_upload(json.dumps({'type':'FeatureCollection','features':[], 'gauge_model':{'input_text':'bad'}}).encode(), '.geojson')


def test_us_flow_depth_and_rainfall_are_converted(original):
    area, _, _, text = original
    s = sections(text)
    s['OPTIONS'] = [[r[0], 'CFS'] if r[0]=='FLOW_UNITS' else r for r in s['OPTIONS']]
    s['OPTIONS'] = [[r[0], '00:00'] if r[0]=='START_TIME' else r for r in s['OPTIONS']]
    native = ingest(render_sections(s),area)
    node = next(f['properties'] for f in native['features'] if f['properties']['id']=='N_J1')
    assert node['max_depth_m']==pytest.approx(float(s['JUNCTIONS'][0][2])*.3048)
    load=validate_load({'duration_s':1800,'rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':25.4,'duration_s':900},'point_inflows':[{'target_node_id':'N_J1','mode':'volume','volume_m3':300,'duration_s':900,'unit':'m³'}]},native)
    built=sections(build_input(native,load))
    assert float(next(r[-1] for r in built['TIMESERIES'] if r[0].endswith('_RAIN')))==pytest.approx(1.)
    assert float(next(r[-1] for r in built['TIMESERIES'] if r[0].endswith('_IN0')))==pytest.approx((1/3)/.028316846592)


def test_native_catchment_without_polygon_keeps_hydraulic_area(original):
    area, net, _, _=original
    rain=validate_load({'duration_s':1800,'rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':25,'duration_s':900}},net)
    text=build_input(net,rain)
    s=sections(text);s.pop('POLYGONS',None)
    native=ingest(render_sections(s),area)
    catchment=next(f for f in native['features'] if f['properties']['kind']=='catchment')
    assert catchment['geometry'] is None
    assert catchment['properties']['area_m2']==pytest.approx(float(s['SUBCATCHMENTS'][0][3])*10000)
