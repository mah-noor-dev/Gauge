"""Building download fallback for network generation (needs geopandas/osmnx; no network)."""
import sys
import types

import pytest

gpd = pytest.importorskip('geopandas')
ox = pytest.importorskip('osmnx')
from shapely.geometry import Polygon, Point

from app import generation


@pytest.fixture
def fake_swmmanywhere(monkeypatch):
    calls = []
    package = types.ModuleType('swmmanywhere')
    module = types.ModuleType('swmmanywhere.prepare_data')
    module.download_buildings_bbox = lambda *a: calls.append('original')
    package.prepare_data = module
    monkeypatch.setitem(sys.modules, 'swmmanywhere', package)
    monkeypatch.setitem(sys.modules, 'swmmanywhere.prepare_data', module)
    return module, calls


def footprints(*a, **k):
    return gpd.GeoDataFrame({'building': ['yes', 'yes']}, geometry=[Polygon([(74.456, 31.468), (74.457, 31.468), (74.457, 31.469)]), Point(74.46, 31.47)], crs='EPSG:4326')


def test_overture_network_failure_falls_back_to_osm(fake_swmmanywhere, monkeypatch, tmp_path):
    module, calls = fake_swmmanywhere
    def slow(*a):
        raise OSError('AWS Error NETWORK_CONNECTION during GetObject operation: Timeout was reached')
    monkeypatch.setattr(generation, '_overture_buildings', slow)
    monkeypatch.setattr(ox, 'features_from_bbox', footprints)
    target = tmp_path / 'building.geoparquet'
    with generation.building_source():
        module.download_buildings_bbox(target, (74.455, 31.467, 74.465, 31.474))
    out = gpd.read_parquet(target)
    assert len(out) == 1 and out.crs.to_epsg() == 4326  # the point was dropped, polygon kept
    assert generation.BUILDING_SOURCE['value'] == 'OpenStreetMap buildings'
    module.download_buildings_bbox(target, None)
    assert calls == ['original']  # restored after generation


def test_overture_only_mode_raises(fake_swmmanywhere, monkeypatch, tmp_path):
    module, _ = fake_swmmanywhere
    monkeypatch.setenv('GAUGE_BUILDING_SOURCE', 'overture')
    monkeypatch.setattr(generation, '_overture_buildings', lambda *a: (_ for _ in ()).throw(OSError('timeout')))
    with pytest.raises(OSError), generation.building_source():
        module.download_buildings_bbox(tmp_path / 'b.geoparquet', (0, 0, 1, 1))


def test_osm_mode_skips_overture_and_handles_empty_area(fake_swmmanywhere, monkeypatch, tmp_path):
    module, _ = fake_swmmanywhere
    monkeypatch.setenv('GAUGE_BUILDING_SOURCE', 'osm')
    monkeypatch.setattr(generation, '_overture_buildings', lambda *a: pytest.fail('Overture must not be used'))
    def empty(*a, **k):
        raise ox._errors.InsufficientResponseError('No matching features')
    monkeypatch.setattr(ox, 'features_from_bbox', empty)
    target = tmp_path / 'b.geoparquet'
    with generation.building_source():
        module.download_buildings_bbox(target, (0, 0, 1, 1))
    assert len(gpd.read_parquet(target)) == 0


def test_area_without_waterways_gives_empty_river_graph(monkeypatch):
    nx = pytest.importorskip('networkx')
    package = types.ModuleType('swmmanywhere')
    module = types.ModuleType('swmmanywhere.prepare_data')

    class InsufficientResponseError(Exception):
        pass

    def no_water(bbox):
        raise InsufficientResponseError('No data elements in server response. Check query location/filters and log.')
    module.download_river = no_water
    package.prepare_data = module
    monkeypatch.setitem(sys.modules, 'swmmanywhere', package)
    monkeypatch.setitem(sys.modules, 'swmmanywhere.prepare_data', module)
    with generation.river_compatibility():
        graph = module.download_river((0, 0, 1, 1))
    assert isinstance(graph, nx.MultiDiGraph) and graph.number_of_nodes() == 0
    assert module.download_river is no_water

    def broken(bbox):
        raise InsufficientResponseError('Overpass server busy')
    module.download_river = broken
    with pytest.raises(InsufficientResponseError), generation.river_compatibility():
        module.download_river((0, 0, 1, 1))
