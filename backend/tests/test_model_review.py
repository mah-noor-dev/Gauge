"""Native extent review must preserve hydraulics and reject ambiguous repairs."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from shapely.geometry import shape, box, mapping

from app import domain
from app.model_review import extent_proposal
from app.solver import build_input
from app.swmm_input import parse_swmm, georeference, sections, render_sections


@pytest.fixture
def native_case():
    fixtures = Path(__file__).resolve().parents[2] / 'examples'
    area, _ = domain.boundary(json.loads((fixtures/'study_area.geojson').read_text()))
    network, report = domain.validate_network(json.loads((fixtures/'reference_network.geojson').read_text()), {}, area, 'Synthetic reference; not surveyed.')
    assert not report['errors']
    load = domain.validate_load({'duration_s':1800,'rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':25,'duration_s':900}}, network)
    source = sections(build_input(network, load))
    # Two triangles touching at a vertex. No area is created or discarded.
    points = [(0,0),(0,2),(1,1),(2,2),(2,0),(1,1),(0,0)]
    source['POLYGONS'] = [r for r in source['POLYGONS'] if r[0]!='C1'] + [['C1',72.301+x*.0004,30.804+y*.0004] for x,y in points]
    raw, _ = parse_swmm(render_sections(source).encode())
    raw = georeference(raw, 'EPSG:4326', 'source_crs', area)
    return area, raw


def test_equal_area_repair_preserves_original_input(native_case):
    area, raw = native_case
    repaired = next(f for f in raw['features'] if f['properties']['id']=='C_C1')
    assert repaired['geometry']['type']=='MultiPolygon'
    assert shape(repaired['geometry']).is_valid
    assert repaired['properties']['map_geometry_repair']['relative_area_change'] < 1e-8
    review = extent_proposal(raw, area, 'Native reference, not surveyed.')
    assert not review['validation']['errors']
    assert review['repairs']==1
    assert review['network']['gauge_model']['input_text']==raw['gauge_model']['input_text']
    assert build_input(review['network'],None)==build_input(raw,None)
    assert [f['properties'].get('area_m2') for f in review['network']['features']]==[f['properties'].get('area_m2') for f in raw['features']]


def test_zero_area_bowtie_is_not_guessed(native_case):
    area, raw = native_case
    source = sections(raw['gauge_model']['input_text'])
    source['POLYGONS'] = [r for r in source['POLYGONS'] if r[0]!='C1'] + [['C1',72.301+x*.0004,30.804+y*.0004] for x,y in [(0,0),(2,2),(0,2),(2,0),(0,0)]]
    rebuilt,_ = parse_swmm(render_sections(source).encode())
    rebuilt = georeference(rebuilt,'EPSG:4326','source_crs',area)
    catch = next(f for f in rebuilt['features'] if f['properties']['id']=='C_C1')
    assert not catch['properties'].get('map_geometry_repair')
    _, report = domain.validate_network(rebuilt,{},area,'Ambiguous ring test.')
    assert any(e['element']=='C_C1' for e in report['errors'])


def test_coverage_failure_does_not_invent_disconnections(native_case):
    _, raw = native_case
    small = mapping(box(72.302,30.802,72.305,30.804))
    _, report = domain.validate_network(raw,{},small,'Coverage regression.')
    assert any('outside' in e['message'] for e in report['errors'])
    assert not any('connection to any outfall' in e['message'] for e in report['errors'])
    review=extent_proposal(raw,small,'Coverage regression.')
    assert review['area_m2']>review['current_area_m2']
    assert not review['validation']['errors']
    assert shape(review['boundary']).covers(shape(small))


def test_real_orphan_still_blocks_acceptance(native_case):
    area, raw = native_case
    bad=deepcopy(raw)
    bad['features']=[f for f in bad['features'] if f['properties']['id']!='L_P3']
    _,report=domain.validate_network(bad,{},area,'Disconnected topology regression.')
    assert any('connection to any outfall' in e['message'] for e in report['errors'])


def test_schematic_review_and_oversize_extent_rejected(native_case):
    area, raw = native_case
    bad=deepcopy(raw);bad['gauge_model']['coordinate_mode']='schematic_fit'
    with pytest.raises(ValueError,match='declared geographical CRS'):
        extent_proposal(bad,area,'Reference.')
    far_away=mapping(box(72.4,30.8,72.401,30.801))
    with pytest.raises(ValueError,match='5 km'):
        extent_proposal(raw,far_away,'Reference.')
