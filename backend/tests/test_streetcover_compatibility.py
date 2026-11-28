from types import SimpleNamespace

import geopandas as gpd
import networkx as nx
import pytest

from app.generation import streetcover_compatibility
from swmmanywhere import parameters
from swmmanywhere.graph_utilities import graphfcns, validate_graphfcn_list
from swmmanywhere.swmmanywhere import load_config


def roads(lanes=None):
    graph=nx.MultiDiGraph(crs='EPSG:32643')
    graph.add_node(1,x=430000.,y=3480000.)
    graph.add_node(2,x=430100.,y=3480000.)
    graph.add_edge(1,2,length=100.,highway='residential',edge_type='street',network_type='drive')
    if lanes is not None:graph[1][2][0]['lanes']=lanes
    return graph


def cover_area(graph,path):
    fixed=graphfcns['fix_geometries'](graph)
    graphfcns['calculate_streetcover'](fixed,
        subcatchment_derivation=parameters.get_full_parameters()['subcatchment_derivation'],
        addresses=SimpleNamespace(model_paths=SimpleNamespace(streetcover=path)))
    return gpd.read_parquet(path).geometry.area.sum()


def test_missing_lanes_use_existing_calculation_and_restore_contract(tmp_path):
    graph=roads()
    steps=load_config(validation=False)['graphfcn_list']
    original=list(graphfcns['calculate_streetcover'].required_edge_attributes)
    with pytest.raises(ValueError,match='calculate_streetcover'):
        validate_graphfcn_list(steps,graph)
    with streetcover_compatibility():
        validate_graphfcn_list(steps,graph)
        missing=cover_area(graph,tmp_path/'missing.geoparquet')
    assert graphfcns['calculate_streetcover'].required_edge_attributes==original
    explicit=cover_area(roads(1),tmp_path/'explicit.geoparquet')
    assert missing==pytest.approx(explicit) and missing>0
    assert 'lanes' not in graph[1][2][0]  # Never manufacture an observed source tag.


def test_geometry_remains_required_and_tagged_lanes_are_preserved(tmp_path):
    graph=roads(2)
    with streetcover_compatibility():
        with pytest.raises(ValueError,match='calculate_streetcover'):
            validate_graphfcn_list(['calculate_streetcover'],graph)
        area=cover_area(graph,tmp_path/'two.geoparquet')
    one=cover_area(roads(1),tmp_path/'one.geoparquet')
    assert area==pytest.approx(2*one)
    assert graph[1][2][0]['lanes']==2


def test_contract_is_restored_on_generation_error():
    original=list(graphfcns['calculate_streetcover'].required_edge_attributes)
    with pytest.raises(RuntimeError,match='source failure'):
        with streetcover_compatibility():raise RuntimeError('source failure')
    assert graphfcns['calculate_streetcover'].required_edge_attributes==original
