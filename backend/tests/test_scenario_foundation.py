"""Schema v4 foundation: catalogue seed rules and GIS storage support (no database needed)."""
import copy
import json
from pathlib import Path

import pytest

from app import catalogue
from app.domain import boundary, validate_network, validate_load
from app.solver import build_input, execute

FIX = Path(__file__).resolve().parents[2] / 'examples'
STRESS = {'duration_s': 1800, 'point_inflows': [{'target_node_id': 'J1', 'mode': 'volume', 'volume_m3': 30000, 'duration_s': 900, 'unit': 'm³'}]}


@pytest.fixture
def accepted():
    area, _ = boundary(json.loads((FIX / 'study_area.geojson').read_text()))
    network, report = validate_network(json.loads((FIX / 'reference_network.geojson').read_text()), {}, area, 'Synthetic test fixture; not surveyed.')
    assert report['errors'] == []
    return area, network


def as_storage(network, node_id, area_m2, depth_m):
    out = copy.deepcopy(network)
    for f in out['features']:
        p = f['properties']
        if p['id'] == node_id:
            p.update(kind='storage', storage_area_m2=area_m2, max_depth_m=depth_m)
    return out


def test_seed_catalogue_is_valid_and_has_no_invented_costs():
    catalogue.validate_items(catalogue.SEED_V1)
    codes = {i['type_code'] for i in catalogue.SEED_V1}
    assert codes == {'pipe_enlarge', 'new_pipe', 'storage_tank', 'permeable_surface', 'partial_blockage'}
    assert all(i.get('unit_cost') is None for i in catalogue.SEED_V1)


def test_catalogue_hash_is_stable_and_content_sensitive():
    items = [dict(i, unit_cost=None, source_note=catalogue.UNSOURCED) for i in catalogue.SEED_V1]
    first = catalogue.items_hash(catalogue.SEED_META, items)
    assert first == catalogue.items_hash(catalogue.SEED_META, list(reversed(items)))
    changed = copy.deepcopy(items)
    changed[0]['parameters'][0]['max'] = 4.0
    assert first != catalogue.items_hash(catalogue.SEED_META, changed)


def test_catalogue_rejects_bad_defaults_and_unsourced_costs():
    bad = copy.deepcopy(catalogue.SEED_V1)
    bad[0]['parameters'][0]['default'] = 99
    with pytest.raises(ValueError):
        catalogue.validate_items(bad)
    priced = copy.deepcopy(catalogue.SEED_V1)
    priced[0].update(unit_cost=1000, source_note='')
    with pytest.raises(ValueError):
        catalogue.validate_items(priced)


def test_storage_node_validates_and_round_trips(accepted):
    area, network = accepted
    normalized, report = validate_network(as_storage(network, 'J2', 500, 2.5), {}, area, 'Storage test.')
    assert report['errors'] == []
    j2 = next(f['properties'] for f in normalized['features'] if f['properties']['id'] == 'J2')
    assert j2['kind'] == 'storage' and j2['storage_area_m2'] == 500 and j2['max_depth_m'] == 2.5
    # Re-validating normalized output is stable (scenario engine relies on this).
    again, report2 = validate_network(normalized, {}, area, 'Storage test.')
    assert report2['errors'] == [] and again == normalized


def test_storage_requires_area(accepted):
    area, network = accepted
    broken = as_storage(network, 'J2', 500, 2.5)
    for f in broken['features']:
        f['properties'].pop('storage_area_m2', None)
    _, report = validate_network(broken, {}, area, 'Storage test.')
    assert any(e['element'] == 'J2' and 'storage_area_m2' in e['message'] for e in report['errors'])


def test_storage_section_written_for_gis_networks(accepted):
    area, network = accepted
    normalized, _ = validate_network(as_storage(network, 'J2', 500, 2.5), {}, area, 'Storage test.')
    text = build_input(normalized, validate_load(STRESS, normalized))
    block = text.split('[STORAGE]')[1].split('[')[0].split()
    assert block[0] == 'J2' and block[4] == 'FUNCTIONAL'
    assert [float(x) for x in block[1:4] + block[5:10]] == [10.2, 2.5, 0, 0, 0, 500, 0, 0]
    assert '\nJ2 ' not in text.split('[JUNCTIONS]')[1].split('[')[0]
    assert '\nJ2 ' in text.split('[COORDINATES]')[1].split('[')[0]


def test_storage_reduces_overflow_in_real_swmm_run(accepted):
    area, network = accepted
    base = execute(network, validate_load(STRESS, network))['summary']
    with_tank, _ = validate_network(as_storage(network, 'J1', 5000, 4.0), {}, area, 'Storage test.')
    tank = execute(with_tank, validate_load(STRESS, with_tank))['summary']
    assert tank['diagnostics']['routing_continuity_error_pct'] is not None
    assert tank['overflow_volume_m3'] < base['overflow_volume_m3']


class FakeSession:
    def scalar(self, *_):
        return 0
    def add(self, *_):
        pass
    def flush(self):
        pass


def test_publish_rejects_priced_item_without_source():
    items = copy.deepcopy(catalogue.SEED_V1)
    items[0].update(unit_cost=5000, source_note=None)
    with pytest.raises(ValueError, match='source reference'):
        catalogue.publish(FakeSession(), catalogue.SEED_META, items)
