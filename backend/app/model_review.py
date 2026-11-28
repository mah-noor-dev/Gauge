"""Rebuild native display geometry and propose, never silently adopt, its extent."""
from copy import deepcopy

from shapely.geometry import box, mapping

from . import domain
from .swmm_input import parse_swmm, georeference


def extent_proposal(payload, current_area, source_note):
    model=payload.get('gauge_model',{})
    if model.get('coordinate_mode')!='source_crs' or not model.get('source_crs'):
        raise ValueError('Extent review requires a native model with a declared geographical CRS.')
    rebuilt,_=parse_swmm(model['input_text'].encode('utf-8'))
    rebuilt=georeference(rebuilt,model['source_crs'],'source_crs',current_area)
    # Retain acquisition provenance and historical source checksum verbatim.
    rebuilt['gauge_model']=deepcopy(model)
    geometries=[domain.geometry(current_area,'Polygon')]
    for feature in rebuilt['features']:
        if feature['geometry'] is not None:
            geometries.append(domain.geometry(feature['geometry']))
    proposed=box(min(g.bounds[0] for g in geometries),min(g.bounds[1] for g in geometries),
                 max(g.bounds[2] for g in geometries),max(g.bounds[3] for g in geometries))
    proposed_json,area_m2=domain.boundary(mapping(proposed))
    _,before=domain.boundary(current_area)
    normalized,report=domain.validate_network(rebuilt,{},proposed_json,source_note)
    return {'boundary':proposed_json,'area_m2':area_m2,'current_area_m2':before,
            'repairs':sum(bool(f['properties'].get('map_geometry_repair')) for f in rebuilt['features']),
            'network':normalized,'validation':report,
            'proposal_digest':domain.digest({'network':domain.digest(payload),'current_area':current_area,
                                           'proposed_area':proposed_json,'normalized':domain.digest(normalized)})}
