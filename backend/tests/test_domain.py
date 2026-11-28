import json
from pathlib import Path
import pytest
from app.domain import boundary,validate_network,validate_load
from app.solver import build_input,classify,execute

FIX=Path(__file__).resolve().parents[2]/'examples'

@pytest.fixture
def accepted():
    area,_=boundary(json.loads((FIX/'study_area.geojson').read_text()))
    network,report=validate_network(json.loads((FIX/'reference_network.geojson').read_text()),{},area,'Synthetic integration fixture; not surveyed.')
    assert report['errors']==[]
    return area,network

def test_invalid_and_oversized_boundary():
    for g in [{'type':'Point','coordinates':[72,30]},{'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1],[0,1],[0,0]]]}]:
        with pytest.raises(ValueError):boundary(g)

def test_missing_endpoint_and_negative_diameter(accepted):
    area,_=accepted
    _,report=validate_network(json.loads((FIX/'invalid_network.geojson').read_text()),{},area,'Deliberately invalid test input.')
    assert any('missing node' in e['message'] for e in report['errors'])
    assert any('permitted range' in e['message'] for e in report['errors'])

def test_duplicate_ids_and_outside_geometry(accepted):
    area,network=accepted
    network=json.loads(json.dumps(network));network['features'][0]['properties']['id']=network['features'][1]['properties']['id']
    _,report=validate_network(network,{},area,'Synthetic duplicate test.')
    assert any('Duplicate' in e['message'] for e in report['errors'])

def test_load_units_conversion_and_negative_rejection(accepted):
    _,network=accepted
    p={'duration_s':3600,'rainfall':None,'point_inflows':[{'mode':'volume','unit':'m³','target_node_id':'J1','volume_m3':300,'duration_s':1800}]}
    assert validate_load(p,network)['point_inflows'][0]['flow_m3_s']==pytest.approx(1/6)
    p['point_inflows'][0]['volume_m3']=-1
    with pytest.raises(ValueError):validate_load(p,network)
    p['point_inflows'][0].update(volume_m3=300,duration_s=1800.5)
    with pytest.raises(ValueError):validate_load(p,network)

def test_profile_order_units_and_integral(accepted):
    _,network=accepted
    p={'duration_s':3600,'rainfall':{'mode':'profile','unit':'mm/h','samples':[{'time_s':0,'value':20},{'time_s':1800,'value':10},{'time_s':3600,'value':0}]}}
    assert validate_load(p,network)['total_rainfall_mm']==15
    p['rainfall']['samples'][1]['time_s']=0
    with pytest.raises(ValueError):validate_load(p,network)

def test_solver_input_preserves_load_and_network(accepted):
    _,network=accepted
    p=validate_load({'duration_s':3600,'rainfall':{'mode':'constant','unit':'mm/h','intensity_mm_h':25,'duration_s':1800}},network)
    text=build_input(network,p)
    assert '[SUBCATCHMENTS]' in text and '25.0' in text and '[CONDUITS]' in text
    assert classify(.95,1)=='Near capacity'
    assert classify(.2,1,.001)=='Overloaded'

def test_swmm_overflow_and_final_continuity_diagnostics(accepted):
    _,network=accepted
    load=validate_load({'duration_s':1800,'point_inflows':[{'target_node_id':'J1','mode':'volume','volume_m3':30000,'duration_s':900,'unit':'m³'}]},network)
    result=execute(network,load)
    assert result['summary']['verdict']=='Overloaded'
    assert result['summary']['overflow_point_count']>=1
    assert 1000<result['summary']['overflow_volume_m3']<30100
    assert result['summary']['first_overflow_s'] is not None
    assert result['summary']['diagnostics']['runoff_continuity_error_pct'] is None
    assert result['summary']['diagnostics']['routing_continuity_error_pct'] is not None
    assert any(x['status']=='Overloaded' for x in result['series']['J1'])
