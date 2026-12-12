"""Comparison rules (FR-21, BR-7) without a database."""
import copy
import json
from pathlib import Path

import pytest

from app import catalogue, comparison as cmp
from app import scenario as engine
from app.domain import boundary, validate_network, validate_load
from app.solver import execute

FIX = Path(__file__).resolve().parents[2] / 'examples'


def run(**k):
    base = {'id': 'base0000', 'state': 'SUCCEEDED', 'project_id': 'p', 'scenario_revision_id': None, 'baseline_version_id': 'n1',
            'load_id': 'l1', 'manifest': {'load_hash': 'h', 'metric_policy': 'm'}}
    return {**base, **k}


def test_compatible_runs_have_no_reasons():
    assert cmp.compatibility(run(), [run(id='s1', scenario_revision_id='r1'), run(id='s2', scenario_revision_id='r2')]) == []


@pytest.mark.parametrize('change,message', [
    ({'load_id': 'l2'}, 'different load'),
    ({'baseline_version_id': 'n2'}, 'different baseline'),
    ({'state': 'FAILED'}, 'not completed'),
    ({'scenario_revision_id': None}, 'not a scenario run'),
    ({'manifest': {'load_hash': 'h', 'metric_policy': 'other'}}, 'capacity policy'),
])
def test_incompatible_runs_are_refused_with_reason(change, message):
    reasons = cmp.compatibility(run(), [run(**{'id': 's1', 'scenario_revision_id': 'r1', **change})])
    assert any(message in r for r in reasons)


def test_limits_on_selection():
    assert cmp.compatibility(run(), [])
    five = [run(id=f's{i}', scenario_revision_id=f'r{i}') for i in range(5)]
    assert any('at most 4' in r for r in cmp.compatibility(run(), five))
    assert any('baseline run' in r for r in cmp.compatibility(run(scenario_revision_id='r0'), [run(id='s1', scenario_revision_id='r1')]))


def element(status='Within capacity', overflow=0.0, depth=0.2):
    return {'capacity_status': status, 'overflow_volume_m3': overflow, 'max_depth_m': depth, 'peak_flow_m3s': 0.1}


def test_asset_outcome_rules():
    assert cmp.asset_outcome(element('Overloaded', 100), element('Near capacity', 0)) == 'better'
    assert cmp.asset_outcome(element('Overloaded', 100), element('Overloaded', 50)) == 'better'
    assert cmp.asset_outcome(element('Overloaded', 100), element('Overloaded', 100.3)) == 'unchanged'
    assert cmp.asset_outcome(element('Within capacity', 0, 0.2), element('Within capacity', 0, 0.5)) == 'unchanged'
    assert cmp.asset_outcome(element('Within capacity'), element('Overloaded', 5)) == 'worse'


def test_real_runs_compare_enlargement_against_blockage():
    area, _ = boundary(json.loads((FIX / 'study_area.geojson').read_text()))
    net, _ = validate_network(json.loads((FIX / 'reference_network.geojson').read_text()), {}, area, 'Synthetic test fixture; not surveyed.')
    items = {i['type_code']: dict(i, unit_cost=None) for i in catalogue.SEED_V1}
    load = validate_load({'duration_s': 1800, 'point_inflows': [{'target_node_id': 'J1', 'mode': 'volume', 'volume_m3': 1000, 'duration_s': 900, 'unit': 'm³'}]}, net)
    meta = {'currency': 'PKR', 'cost_year': 2026}
    good, _, _ = engine.build(net, [{'type_code': 'pipe_enlarge', 'targets': {'link_id': 'P1'}, 'params': {'new_diameter_m': 0.9}}], items, meta, area, 'x')
    bad, _, _ = engine.build(net, [{'type_code': 'partial_blockage', 'targets': {'link_id': 'P1'}, 'params': {'blocked_fraction': 0.8}}], items, meta, area, 'x')
    nocost = {'available': False, 'total': None, 'currency': 'PKR', 'cost_year': 2026}
    info = [{'run_id': 'a', 'scenario_id': 's', 'scenario_name': 'Enlarge', 'revision': 2, 'interventions': [], 'total_cost': nocost},
            {'run_id': 'b', 'scenario_id': 't', 'scenario_name': 'Blocked', 'revision': 2, 'interventions': [], 'total_cost': nocost}]
    kinds = {f['properties']['id']: f['properties']['kind'] for f in net['features']}
    out = cmp.compare(execute(net, load), [execute(good, load), execute(bad, load)], info, kinds)
    enlarge, blocked = out['scenarios']
    assert enlarge['summary']['overflow_reduction_m3'] > 0 and blocked['summary']['overflow_reduction_m3'] < 0
    assert next(r for r in enlarge['assets'] if r['id'] == 'J1')['outcome'] == 'better'
    assert next(r for r in blocked['assets'] if r['id'] == 'J1')['outcome'] == 'worse'
    assert enlarge['cost']['available'] is False and enlarge['cost']['per_m3_overflow_reduced'] is None
    view = {'id': 'c1', 'created_at': 'now', 'result': out,
            'manifest': {'baseline_network_version': 1, 'baseline_network_digest': 'd', 'load_name': 'L', 'load_revision': 1, 'load_hash': 'h', 'metric_policy': 'm'}}
    assert cmp.pdf(view, 'Test project', Path(__file__).resolve().parents[1] / 'fonts').read().startswith(b'%PDF')
