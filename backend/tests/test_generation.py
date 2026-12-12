"""Adapter checks use explicit synthetic inputs, never claim live Lahore data."""
import json
from pathlib import Path

import pytest

from app import domain
from app.generation import make_config, convert_generated
from app.solver import build_input, execute
from app.swmm_check import verify_input
from app.swmm_input import sections, render_sections

FIX = Path(__file__).resolve().parents[2]/'examples'


def source():
    area, _ = domain.boundary(json.loads((FIX/'study_area.geojson').read_text()))
    network, _ = domain.validate_network(json.loads((FIX/'reference_network.geojson').read_text()), {}, area, 'Synthetic reference input.')
    load = domain.validate_load({'duration_s':1800,'rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':25,'duration_s':900}}, network)
    return area, network, load


def test_bounded_generator_configuration(tmp_path):
    area, _, _ = source()
    config = make_config(area, tmp_path, 'case')
    assert isinstance(config['base_dir'], Path) and config['run_model'] is False
    assert len(config['bbox']) == 4
    with pytest.raises(ValueError, match='5 km²'):
        make_config({'type':'Polygon','coordinates':[[[74,31],[75,31],[75,32],[74,32],[74,31]]]},tmp_path,'large')


def test_generator_file_rain_removed_and_native_hydraulics_preserved(tmp_path):
    area, net, load = source()
    s = sections(build_input(net, load))
    s['RAINGAGES'] = [['RG','INTENSITY','00:05',1,'FILE','private-rain.dat','1','MM']]
    path = tmp_path/'model.inp'
    path.write_text(render_sections(s))
    native = convert_generated(path, area, 'contract-test', 'EPSG:4326')
    assert sections(native['gauge_model']['input_text'])['CONDUITS'] == s['CONDUITS']
    assert 'FILE' not in sections(native['gauge_model']['input_text'])['RAINGAGES'][0]
    normalized, report = domain.validate_network(native, {}, area, 'Estimated test output.')
    assert not report['errors']
    assert all(f['properties']['source_label']=='Estimated' for f in normalized['features'])
    saved_load = domain.validate_load({'duration_s':1800,'rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':25,'duration_s':900}}, normalized)
    assert execute(normalized, saved_load)['summary']['peak_depth_m'] > 0


def test_engine_rejects_invalid_native_reference():
    _, network, load = source()
    text = build_input(network, load)
    verify_input(text)
    s = sections(text)
    s['CONDUITS'][0][1] = 'MISSING_NODE'
    with pytest.raises(ValueError, match='SWMM rejected'):
        verify_input(render_sections(s))
