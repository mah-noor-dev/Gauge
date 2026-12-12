"""Pure, unit-aware validation shared by the API and solver adapter."""
import csv
import hashlib
import io
import json
import math
import re
from shapely.geometry import shape, mapping, LineString
from pyproj import Geod

GEOD = Geod(ellps='WGS84')
FIELDS = ['id', 'kind', 'longitude', 'latitude', 'invert_m', 'max_depth_m', 'from_node', 'to_node', 'diameter_m', 'roughness', 'width_m', 'depth_m', 'outlet_node', 'impervious_pct', 'slope_pct', 'n_imperv', 'n_perv', 'dstore_imperv_mm', 'dstore_perv_mm', 'horton_max_mm_h', 'horton_min_mm_h', 'horton_decay_h', 'horton_dry_days', 'storage_area_m2']
KINDS = {'node':'junction','junction':'junction','outfall':'outfall','pipe':'pipe','conduit':'pipe','channel':'channel','catchment':'catchment','storage':'storage'}

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()).hexdigest()

def num(value, field, minimum=None, maximum=None):
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field}: enter a number with the declared unit.')
    if not math.isfinite(n) or (minimum is not None and n < minimum) or (maximum is not None and n > maximum):
        raise ValueError(f'{field}: value is outside the permitted range ({minimum} to {maximum}).')
    return n

def geometry(raw, kind=None):
    try:
        g = shape(raw)
    except Exception:
        raise ValueError('Geometry cannot be parsed.')
    if g.is_empty or not g.is_valid or (kind and g.geom_type != kind):
        raise ValueError(f'Provide a valid {kind or "geometry"}; check ring closure and self-intersections.')
    a,b,c,d = g.bounds
    if not all(math.isfinite(x) for x in [a,b,c,d]) or a < -180 or c > 180 or b < -90 or d > 90:
        raise ValueError('Coordinates must be finite EPSG:4326 longitude/latitude values.')
    return g

def boundary(raw):
    if raw.get('type') == 'FeatureCollection':
        if len(raw.get('features', [])) != 1:
            raise ValueError('Boundary must contain exactly one polygon feature.')
        raw = raw['features'][0]
    if raw.get('type') == 'Feature':
        raw = raw['geometry']
    g = geometry(raw, 'Polygon')
    if len(g.exterior.coords) > 5000:
        raise ValueError('Boundary has too many vertices (maximum 5,000).')
    area = abs(GEOD.geometry_area_perimeter(g)[0])
    if not 1 <= area <= 5_000_000:
        raise ValueError(f'Study area is {area / 1e6:.3f} km². Select between 1 m² and 5 km².')
    return mapping(g), area

def parse_upload(data, extension):
    if extension == '.inp':
        from .swmm_input import parse_swmm
        return parse_swmm(data)
    if extension == '.geojson' or extension == '.json':
        raw = json.loads(data.decode('utf-8-sig'), parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite JSON number.')))
        if 'gauge_model' in raw:
            raise ValueError('Native model metadata can only be created from a SWMM .inp import.')
        if raw.get('type') != 'FeatureCollection':
            raise ValueError('Upload a GeoJSON FeatureCollection.')
        features = raw.get('features', [])
    elif extension == '.csv':
        reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig')))
        if not reader.fieldnames:
            raise ValueError('CSV requires a header row.')
        features = [{'type':'Feature','geometry':None,'properties':r} for r in reader]
    else:
        raise ValueError('Supported formats are GeoJSON, CSV and self-contained SWMM .inp.')
    if not 1 <= len(features) <= 5000:
        raise ValueError('Upload between 1 and 5,000 features.')
    if any(not isinstance(f, dict) or not isinstance(f.get('properties'), dict) for f in features):
        raise ValueError('Every feature must have a properties object.')
    columns = sorted(set(k for f in features for k in f['properties']))
    return {'type':'FeatureCollection','features':features}, columns

def validate_network(raw, field_mapping, area, source_note):
    if 'gauge_model' in raw:
        from .swmm_input import validate_native
        label = 'Estimated' if raw['gauge_model'].get('generator') else 'Imported'
        return validate_native(raw, area, source_note, label)
    errors, warnings, features = [], [], []
    nodes, links, catchments, ids = {}, [], [], set()
    bounds = geometry(area, 'Polygon')
    def issue(target, key, msg):
        target.append({'element':key,'message':msg})
    for index, f in enumerate(raw['features']):
        p = f['properties']
        v = {k:p.get(field_mapping.get(k, k)) for k in FIELDS}
        key = str(v.get('id') or f'row-{index+1}').strip()
        try:
            if not v.get('id') or not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', key):
                raise ValueError('id: use 1–60 letters, digits, hyphens or underscores.')
            if key in ids:
                raise ValueError('Duplicate element ID.')
            ids.add(key)
            kind = KINDS.get(str(v.get('kind') or '').lower().strip())
            if not kind:
                raise ValueError('kind: supported types are junction, storage, outfall, pipe, channel and catchment.')
            props = {'id':key,'kind':kind,'source_label':'Imported','source_note':source_note}
            g = f.get('geometry')
            if kind in ['junction','storage','outfall']:
                if g is None:
                    g = {'type':'Point','coordinates':[num(v['longitude'],'longitude',-180,180),num(v['latitude'],'latitude',-90,90)]}
                geom = geometry(g, 'Point')
                props['invert_m'] = num(v['invert_m'],'invert_m',-500,9000)
                props['max_depth_m'] = num(v['max_depth_m'],'max_depth_m',0.01,100) if kind in ['junction','storage'] else 0.0
                if kind == 'storage':
                    # Prismatic storage: constant plan area over its depth (SWMM FUNCTIONAL, A=0, B=0, C=area).
                    props['storage_area_m2'] = num(v['storage_area_m2'],'storage_area_m2',1,1000000)
                nodes[key] = {'type':'Feature','geometry':mapping(geom),'properties':props}
            elif kind in ['pipe','channel']:
                props.update(from_node=str(v['from_node'] or ''),to_node=str(v['to_node'] or ''),roughness=num(v['roughness'],'roughness',0.005,0.3))
                if kind == 'pipe':
                    props['diameter_m'] = num(v['diameter_m'],'diameter_m',0.01,20)
                else:
                    props.update(width_m=num(v['width_m'],'width_m',0.01,100),depth_m=num(v['depth_m'],'depth_m',0.01,30))
                links.append({'type':'Feature','geometry':g,'properties':props})
                continue
            else:
                geom = geometry(g, 'Polygon')
                area_m2 = abs(GEOD.geometry_area_perimeter(geom)[0])
                if area_m2 <= 0:
                    raise ValueError('Catchment area must be positive.')
                props.update(outlet_node=str(v['outlet_node'] or ''),area_m2=area_m2,impervious_pct=num(v['impervious_pct'],'impervious_pct',0,100),slope_pct=num(v['slope_pct'],'slope_pct',0.001,100),width_m=num(v['width_m'],'width_m',0.01,100000))
                for field, lo, hi in [('n_imperv',.005,.3),('n_perv',.01,.8),('dstore_imperv_mm',0,100),('dstore_perv_mm',0,100),('horton_max_mm_h',0,1000),('horton_min_mm_h',0,1000),('horton_decay_h',.001,100),('horton_dry_days',.01,100)]:
                    props[field] = num(v[field],field,lo,hi)
                if props['horton_min_mm_h'] > props['horton_max_mm_h']:
                    raise ValueError('Horton minimum infiltration cannot exceed the maximum.')
                props['model_assumptions'] = {'pct_zero_imperv':25,'runoff_routing':'OUTLET','pct_routed':100,'offsets_m':0}
                catchments.append({'type':'Feature','geometry':mapping(geom),'properties':props})
            if not bounds.buffer(1e-7).covers(geom):
                raise ValueError('Element geometry is outside the study area.')
        except (ValueError, TypeError, KeyError) as e:
            issue(errors,key,str(e))
    for f in links:
        p, key = f['properties'], f['properties']['id']
        try:
            if p['from_node'] not in nodes or p['to_node'] not in nodes:
                raise ValueError('Pipe/channel endpoint references a missing node.')
            if p['from_node'] == p['to_node']:
                raise ValueError('An element cannot connect a node to itself.')
            a,b = nodes[p['from_node']],nodes[p['to_node']]
            geom = geometry(f['geometry'] or {'type':'LineString','coordinates':[a['geometry']['coordinates'],b['geometry']['coordinates']]}, 'LineString')
            if not bounds.buffer(1e-7).covers(geom):
                raise ValueError('Link lies outside the study area.')
            for coord, node in [(geom.coords[0],a),(geom.coords[-1],b)]:
                if abs(GEOD.inv(*coord[:2],*node['geometry']['coordinates'][:2])[2]) > 2:
                    raise ValueError('Link geometry endpoint is more than 2 m from its referenced node.')
            length = abs(GEOD.geometry_length(geom))
            if length <= .01:
                raise ValueError('Link length must be positive.')
            p['length_m'] = length
            p['slope'] = (a['properties']['invert_m'] - b['properties']['invert_m']) / length
            if p['slope'] <= 0:
                raise ValueError('Gravity pipe/channel must slope downhill. Check invert levels and direction.')
            f['geometry'] = mapping(geom)
            features.append(f)
        except (ValueError, TypeError) as e:
            issue(errors,key,str(e))
    for f in catchments:
        if f['properties']['outlet_node'] not in nodes:
            issue(errors,f['properties']['id'],'Catchment outlet references a missing node.')
        features.append(f)
    features.extend(nodes.values())
    if not nodes or not any(n['properties']['kind'] == 'outfall' for n in nodes.values()):
        issue(errors,'network','At least one junction and one outfall are required.')
    if not any(n['properties']['kind'] == 'junction' for n in nodes.values()) or not links:
        issue(errors,'network','A connected junction and pipe/channel network is required.')
    adjacency = {}
    for f in features:
        p = f['properties']
        if p['kind'] in ['pipe','channel']:
            adjacency.setdefault(p['from_node'],[]).append(p['to_node'])
    for key,n in nodes.items():
        if n['properties']['kind'] == 'outfall':
            continue
        todo, seen, reaches = [key], set(), False
        while todo:
            item = todo.pop()
            if item in seen:
                continue
            seen.add(item)
            if item in nodes and nodes[item]['properties']['kind'] == 'outfall':
                reaches = True
            todo.extend(adjacency.get(item,[]))
        if not reaches:
            issue(errors,key,'No directed path from this junction to an outfall.')
    if not catchments:
        issue(warnings,'network','No catchments supplied. Rainfall simulations require catchments; point-inflow runs remain possible.')
    issue(warnings,'network','Imported parameters and vertical datum require source review; Gauge does not verify surveyed infrastructure.')
    if catchments:
        issue(warnings,'network','Runoff routing uses OUTLET, 25% zero-depression impervious area, and zero conduit offsets. These fixed adapter assumptions are recorded in the run manifest.')
    return {'type':'FeatureCollection','features':features}, {'errors':errors,'warnings':warnings,'counts':{'nodes':len(nodes),'links':len(links),'catchments':len(catchments)}}

def validate_load(payload, network):
    def seconds(value,field,minimum,maximum):
        n=num(value,field,minimum,maximum)
        if abs(n-round(n))>1e-8:raise ValueError(f'{field}: use whole seconds; the initial solver adapter has one-second input resolution.')
        return float(round(n))
    duration = seconds(payload.get('duration_s'),'duration_s',60,86400)
    rainfall = payload.get('rainfall')
    points = payload.get('point_inflows') or []
    if not rainfall and not points:
        raise ValueError('Provide rainfall, point inflow, or both.')
    kinds = {f['properties']['id']:f['properties']['kind'] for f in network['features']}
    def samples(rows, label):
        if not isinstance(rows,list) or not 2 <= len(rows) <= 1500:
            raise ValueError(f'{label}: provide 2–1,500 samples including start and end.')
        out = []
        for row in rows:
            t = seconds(row.get('time_s'),f'{label} time_s',0,duration)
            value = num(row.get('value'),f'{label} value',0,10000)
            if out and t <= out[-1]['time_s']:
                raise ValueError(f'{label}: sample times must be strictly increasing without duplicates.')
            out.append({'time_s':t,'value':value})
        if out[0]['time_s'] != 0 or out[-1]['time_s'] != duration:
            raise ValueError(f'{label}: profile must start at 0 and end at simulation duration.')
        if out[-1]['value'] != 0:
            raise ValueError(f'{label}: final endpoint value must be 0. Samples apply until the next timestamp.')
        return out
    normal = {'duration_s':duration,'rainfall':None,'point_inflows':[],'profile_policy':'piecewise_constant_left','units':{'rainfall':'mm/h','flow':'m³/s','time':'s','volume':'m³'}}
    if rainfall:
        if rainfall.get('unit') != 'mm/h':
            raise ValueError('Rainfall unit must be mm/h.')
        if rainfall.get('mode') == 'constant':
            intensity = num(rainfall.get('intensity_mm_h'),'intensity_mm_h',0,1000)
            rain_duration = seconds(rainfall.get('duration_s',duration),'rainfall duration_s',60,duration)
            rows = [{'time_s':0.,'value':intensity},{'time_s':rain_duration,'value':0.}]
            if rain_duration < duration:
                rows.append({'time_s':duration,'value':0.})
            normal['rainfall'] = {'mode':'constant','intensity_mm_h':intensity,'duration_s':rain_duration,'samples':rows}
        elif rainfall.get('mode') == 'profile':
            normal['rainfall'] = {'mode':'profile','samples':samples(rainfall.get('samples'),'Rainfall')}
        else:
            raise ValueError('Select constant rainfall or a time profile.')
    for point in points:
        target = str(point.get('target_node_id',''))
        if kinds.get(target) not in ['junction', 'storage']:
            raise ValueError('Point inflow must target a junction or storage node in the selected accepted network.')
        if point.get('mode') == 'volume':
            if point.get('unit') != 'm³':
                raise ValueError('Volume unit must be m³.')
            volume = num(point.get('volume_m3'),'volume_m3',0,1e9)
            inflow_seconds = seconds(point.get('duration_s'),'inflow duration_s',1,duration)
            rows = [{'time_s':0.,'value':volume/inflow_seconds},{'time_s':inflow_seconds,'value':0.}]
            if inflow_seconds < duration:
                rows.append({'time_s':duration,'value':0.})
            normal['point_inflows'].append({'target_node_id':target,'mode':'volume','volume_m3':volume,'duration_s':inflow_seconds,'flow_m3_s':volume/inflow_seconds,'samples':rows})
        elif point.get('mode') == 'profile':
            if point.get('unit') != 'm³/s':
                raise ValueError('Flow unit must be m³/s.')
            normal['point_inflows'].append({'target_node_id':target,'mode':'profile','samples':samples(point.get('samples'),'Inflow')})
        else:
            raise ValueError('Select volume or flow profile for point inflow.')
    normal['total_rainfall_mm'] = sum((b['time_s']-a['time_s'])*a['value']/3600 for a,b in zip(normal['rainfall']['samples'], normal['rainfall']['samples'][1:])) if normal['rainfall'] else 0
    return normal
