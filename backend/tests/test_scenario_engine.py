"""Scenario engine: translators on GIS and native SWMM payloads, BR-1 and FR-20 (no database)."""
import copy
import json
from pathlib import Path

import pytest

from app import catalogue, domain
from app import scenario as engine
from app.domain import boundary, validate_network, validate_load
from app.solver import build_input, execute
from app.swmm_input import parse_swmm, georeference, sections

FIX = Path(__file__).resolve().parents[2] / 'examples'
ITEMS = {i['type_code']: dict(i, unit_cost=None) for i in catalogue.SEED_V1}
META = {'currency': 'PKR', 'cost_year': 2026}
STRESS = {'duration_s': 1800, 'point_inflows': [{'target_node_id': 'J1', 'mode': 'volume', 'volume_m3': 30000, 'duration_s': 900, 'unit': 'm³'}]}


@pytest.fixture
def gis():
    area, _ = boundary(json.loads((FIX / 'study_area.geojson').read_text()))
    net, report = validate_network(json.loads((FIX / 'reference_network.geojson').read_text()), {}, area, 'Synthetic test fixture; not surveyed.')
    assert report['errors'] == []
    return area, net


@pytest.fixture
def native(gis):
    area, net = gis
    # Include rainfall so the native text also carries catchments.
    rain = dict(STRESS, rainfall={'mode': 'constant', 'unit': 'mm/h', 'intensity_mm_h': 25, 'duration_s': 900})
    text = build_input(net, validate_load(rain, net))
    raw, _ = parse_swmm(text.encode())
    out, report = validate_network(georeference(raw, 'EPSG:4326', 'source_crs', area), {}, area, 'Native reference; not surveyed.')
    assert report['errors'] == []
    return area, out


def build(area, net, drafts):
    return engine.build(net, drafts, ITEMS, META, area, 'Synthetic test fixture; not surveyed.')


def props(net):
    return {f['properties']['id']: f['properties'] for f in net['features']}


def overflow(net, target='J1', volume=30000):
    load = dict(STRESS, point_inflows=[dict(STRESS['point_inflows'][0], target_node_id=target, volume_m3=volume)])
    return execute(net, validate_load(load, net))['summary']['overflow_volume_m3']


# ------------------------------------------------------------ limits

def test_catalogue_limits_and_unknown_params_rejected(gis):
    area, net = gis
    for params in [{'new_diameter_m': 5}, {'new_diameter_m': 0.9, 'x': 1}, {}]:
        with pytest.raises(engine.InterventionError):
            build(area, net, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': 'P1'}, 'params': params}])
    with pytest.raises(engine.InterventionError, match='larger'):
        build(area, net, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': 'P3'}, 'params': {'new_diameter_m': 0.6}}])
    with pytest.raises(engine.InterventionError, match='must be a pipe'):
        build(area, net, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': 'J1'}, 'params': {'new_diameter_m': 0.9}}])
    with pytest.raises(engine.InterventionError, match='Select'):
        build(area, net, [{'type_code': 'pipe_enlarge', 'targets': {}, 'params': {'new_diameter_m': 0.9}}])


# ------------------------------------------------------------ BR-1 and real hydraulics

def test_baseline_is_never_mutated(gis, native):
    for area, net in [gis, native]:
        before = domain.digest(net)
        build(area, net, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': next(k for k, p in props(net).items() if p['kind'] == 'pipe')}, 'params': {'new_diameter_m': 1.2}},
                          {'type_code': 'storage_tank', 'targets': {'node_id': next(k for k, p in props(net).items() if p['kind'] == 'junction')}, 'params': {'area_m2': 500, 'depth_m': 2}}])
        assert domain.digest(net) == before


def test_pipe_enlarge_gis_reduces_overflow_in_real_run(gis):
    area, net = gis
    out, _, applied = build(area, net, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': 'P1'}, 'params': {'new_diameter_m': 0.9}}])
    assert props(out)['P1']['diameter_m'] == 0.9 and props(net)['P1']['diameter_m'] == 0.45
    assert applied[0]['diff']['changed'] == [{'id': 'P1', 'field': 'diameter_m', 'from': 0.45, 'to': 0.9}]
    assert props(out)['P1']['scenario_change']['type_code'] == 'pipe_enlarge'
    assert overflow(out) < overflow(net)


def test_pipe_enlarge_native_edits_swmm_text_and_matches_gis(gis, native):
    area, gnet = gis
    _, nnet = native
    g, _, _ = build(area, gnet, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': 'P1'}, 'params': {'new_diameter_m': 0.9}}])
    n, _, _ = build(area, nnet, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': 'L_P1'}, 'params': {'new_diameter_m': 0.9}}])
    row = next(r for r in sections(n['gauge_model']['input_text'])['XSECTIONS'] if r[0] == 'P1')
    assert float(row[2]) == 0.9
    assert n['gauge_model']['baseline_input_sha256'] == nnet['gauge_model']['input_sha256'] != n['gauge_model']['input_sha256']
    assert props(n)['L_P1']['diameter_m'] == props(g)['P1']['diameter_m'] == 0.9
    assert overflow(n, 'N_J1') < overflow(nnet, 'N_J1')


def test_partial_blockage_keeps_open_area_and_worsens_overflow(gis):
    area, net = gis
    out, _, applied = build(area, net, [{'type_code': 'partial_blockage', 'targets': {'link_id': 'P1'}, 'params': {'blocked_fraction': 0.8}}])
    assert props(out)['P1']['diameter_m'] ** 2 == pytest.approx(0.2 * 0.45 ** 2)
    assert applied[0]['cost']['cost_basis'] == 'not_applicable' and applied[0]['cost']['available'] is False
    # A moderate storm (1,000 m³) where the network still drains part of the water.
    assert overflow(out, volume=1000) > overflow(net, volume=1000)


def test_storage_tank_gis_and_native(gis, native):
    for (area, net), node in [(gis, 'J1'), (native, 'N_J1')]:
        out, _, applied = build(area, net, [{'type_code': 'storage_tank', 'targets': {'node_id': node}, 'params': {'area_m2': 5000, 'depth_m': 4}}])
        p = props(out)[node]
        assert p['kind'] == 'storage' and p['max_depth_m'] == 4
        assert applied[0]['cost']['quantity'] == 20000 and applied[0]['cost']['total'] is None
        assert overflow(out, node) < overflow(net, node)
    s = sections(out['gauge_model']['input_text'])
    assert not any(r[0] == 'J1' for r in s.get('JUNCTIONS', []))
    assert next(r for r in s['STORAGE'] if r[0] == 'J1')[4] == 'FUNCTIONAL'


def test_storage_tank_rejects_outfall(gis):
    area, net = gis
    with pytest.raises(engine.InterventionError, match='Junction'):
        build(area, net, [{'type_code': 'storage_tank', 'targets': {'node_id': 'O1'}, 'params': {'area_m2': 500, 'depth_m': 2}}])


def test_permeable_surface_reduces_impervious_share(gis, native):
    for (area, net), cid in [(gis, 'C1'), (native, 'C_C1')]:
        c = props(net)[cid]
        treated = c['area_m2'] * c['impervious_pct'] / 100 / 2
        out, _, _ = build(area, net, [{'type_code': 'permeable_surface', 'targets': {'catchment_id': cid}, 'params': {'treated_area_m2': round(treated)}}])
        assert props(out)[cid]['impervious_pct'] == pytest.approx(c['impervious_pct'] - 100 * round(treated) / c['area_m2'])
    too_much = props(gis[1])['C1']['area_m2']
    with pytest.raises(engine.InterventionError, match='exceeds'):
        build(gis[0], gis[1], [{'type_code': 'permeable_surface', 'targets': {'catchment_id': 'C1'}, 'params': {'treated_area_m2': min(too_much, 100000)}}])


def test_new_pipe_gis_and_native(gis, native):
    for (area, net), a, b, new_id in [(gis, 'J1', 'J3', 'SCN_P1'), (native, 'N_J1', 'N_J3', 'L_SCN_P1')]:
        out, _, applied = build(area, net, [{'type_code': 'new_pipe', 'targets': {'from_node': a, 'to_node': b}, 'params': {'diameter_m': 0.6, 'roughness': 0.013}}])
        p = props(out)[new_id]
        assert p['source_label'] == 'Proposed' and p['length_m'] > 0
        assert applied[0]['targets']['new_link_id'] == 'SCN_P1'
        assert applied[0]['cost']['quantity'] == pytest.approx(p['length_m'])
        assert overflow(out, a) < overflow(net, a)
    assert any(r[0] == 'SCN_P1' for r in sections(out['gauge_model']['input_text'])['CONDUITS'])


def test_new_pipe_rules(gis):
    area, net = gis
    rules = [({'from_node': 'J3', 'to_node': 'J1'}, 'downhill'), ({'from_node': 'J1', 'to_node': 'J2'}, 'already connects'),
             ({'from_node': 'J1', 'to_node': 'J1'}, 'different'), ({'from_node': 'O1', 'to_node': 'J1'}, 'Start node')]
    for targets, message in rules:
        with pytest.raises(engine.InterventionError, match=message):
            build(area, net, [{'type_code': 'new_pipe', 'targets': targets, 'params': {'diameter_m': 0.6, 'roughness': 0.013}}])


def test_replay_is_deterministic_and_removal_restores_baseline(gis):
    area, net = gis
    drafts = [{'type_code': 'new_pipe', 'targets': {'from_node': 'J1', 'to_node': 'J3'}, 'params': {'diameter_m': 0.6, 'roughness': 0.013}},
              {'type_code': 'pipe_enlarge', 'targets': {'link_id': 'P1'}, 'params': {'new_diameter_m': 0.9}}]
    first, _, applied = build(area, net, drafts)
    again, _, _ = build(area, net, [{k: i[k] for k in ['type_code', 'targets', 'params']} for i in applied])
    assert domain.digest(first) == domain.digest(again)
    only_enlarge, _, _ = build(area, net, [applied[1]])
    assert 'SCN_P1' not in props(only_enlarge)


def test_affected_components_follow_flow_direction(gis):
    area, net = gis
    out, _, applied = build(area, net, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': 'P2'}, 'params': {'new_diameter_m': 0.9}}])
    a = engine.affected(out, applied[0]['diff'])
    assert a['changed'] == ['P2']
    assert {'J3', 'P3', 'O1'} <= set(a['downstream']) and 'J1' not in a['downstream']
    assert {'J2', 'P1', 'J1', 'C1', 'C2'} <= set(a['upstream']) and 'O1' not in a['upstream']
    assert a['basis'] == 'connectivity'
