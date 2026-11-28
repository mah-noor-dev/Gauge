"""SWMM input ingestion with explicit georeferencing and preserved hydraulics.

FR-06/FR-09: native hydraulic sections are retained, never reconstructed from
map coordinates. External files and unsupported hydraulic objects fail closed.
"""
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import math
import re
import shlex

from pyproj import CRS, Transformer
from shapely.geometry import shape, mapping
from shapely.ops import transform
from shapely import make_valid

FLOW_TO_SI = {'CMS': 1., 'LPS': .001, 'MLD': 1000/86400,
              'CFS': .028316846592, 'GPM': .003785411784/60,
              'MGD': 3785.411784/86400}
US_UNITS = {'CFS', 'GPM', 'MGD'}
SUPPORTED = {
    'TITLE', 'OPTIONS', 'EVAPORATION', 'TEMPERATURE', 'RAINGAGES',
    'SUBCATCHMENTS', 'SUBAREAS', 'INFILTRATION', 'JUNCTIONS', 'OUTFALLS',
    'STORAGE', 'CONDUITS', 'XSECTIONS', 'LOSSES', 'INFLOWS', 'TIMESERIES',
    'CURVES', 'REPORT', 'TAGS', 'MAP', 'COORDINATES', 'VERTICES', 'POLYGONS',
    'BACKDROP', 'LABELS', 'SYMBOLS', 'SNOWPACKS', 'ADJUSTMENTS',
}


def sections(text, allow_external=False):
    """Read SWMM sections without treating file content as executable input."""
    if '\x00' in text:
        raise ValueError('SWMM input contains a NUL byte.')
    result, current = OrderedDict(), None
    for number, line in enumerate(text.splitlines(), 1):
        clean = line.split(';', 1)[0].strip()
        if not clean:
            continue
        match = re.fullmatch(r'\[([A-Za-z_]+)\]', clean)
        if match:
            current = match[1].upper()
            if current in result:
                raise ValueError(f'Duplicate SWMM section [{current}].')
            result[current] = []
        elif current:
            try:
                row = shlex.split(clean, posix=True)
            except ValueError as exc:
                raise ValueError(f'SWMM line {number}: {exc}') from exc
            if row:
                result[current].append(row)
        else:
            raise ValueError(f'SWMM line {number} is outside a section.')
    if not result.get('OPTIONS') or not result.get('CONDUITS'):
        raise ValueError('SWMM input requires [OPTIONS] and [CONDUITS].')
    if result.get('FILES'):
        raise ValueError('[FILES] external file access is not supported. Supply a self-contained model.')
    for name, rows in result.items():
        if rows and name not in SUPPORTED:
            raise ValueError(f'[{name}] is not supported by this import adapter; it will not be silently removed.')
    for name in ([] if allow_external else ['RAINGAGES', 'TIMESERIES', 'TEMPERATURE', 'EVAPORATION']):
        if any('FILE' in [v.upper() for v in row] for row in result.get(name, [])):
            raise ValueError(f'[{name}] references an external file. Supply a self-contained model with inline time series.')
    return result


def number(row, index, label, default=None):
    try:
        value = float(row[index]) if index < len(row) else default
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{label}: expected a finite number.') from exc
    if value is None or not math.isfinite(value):
        raise ValueError(f'{label}: expected a finite number.')
    return value


def indexed(rows, name):
    result = {}
    for row in rows:
        key = row[0]
        if key in result:
            raise ValueError(f'Duplicate {name} ID {key}.')
        result[key] = row
    return result


def parse_swmm(data):
    text = data.decode('utf-8-sig')
    s = sections(text)
    options = {r[0].upper(): r[1] for r in s['OPTIONS'] if len(r) >= 2}
    units = options.get('FLOW_UNITS', 'CFS').upper()
    if units not in FLOW_TO_SI:
        raise ValueError(f'Unsupported SWMM flow units: {units}.')
    length = .3048 if units in US_UNITS else 1.
    rain = 25.4 if units in US_UNITS else 1.
    coords = indexed(s.get('COORDINATES', []), 'coordinate')
    vertices, polygons = {}, {}
    for name, destination in [('VERTICES', vertices), ('POLYGONS', polygons)]:
        for row in s.get(name, []):
            destination.setdefault(row[0], []).append([number(row, 1, name), number(row, 2, name)])
    xs = indexed(s.get('XSECTIONS', []), 'cross-section')
    subareas = indexed(s.get('SUBAREAS', []), 'subarea')
    infiltration = indexed(s.get('INFILTRATION', []), 'infiltration')
    features, nodes = [], {}
    for section, kind in [('JUNCTIONS', 'junction'), ('OUTFALLS', 'outfall'), ('STORAGE', 'storage')]:
        for row in s.get(section, []):
            key = row[0]
            if key in nodes:
                raise ValueError(f'Duplicate SWMM node ID {key}.')
            coord = coords.get(key)
            geometry = {'type': 'Point', 'coordinates': [number(coord, 1, key), number(coord, 2, key)]} if coord else None
            p = {'id': key, 'kind': kind, 'invert_m': number(row, 1, key) * length,
                 'max_depth_m': number(row, 2, key, 0) * length if kind != 'outfall' else 0.,
                 'native_swmm': True}
            item = {'type': 'Feature', 'geometry': geometry, 'properties': p}
            nodes[key] = item
            features.append(item)
    for row in s.get('CONDUITS', []):
        key = row[0]
        if len(row) < 5 or row[1] not in nodes or row[2] not in nodes:
            raise ValueError(f'{key}: conduit references a missing node or required field.')
        cross = xs.get(key)
        if not cross or len(cross) < 3 or cross[1].upper() not in ['CIRCULAR', 'RECT_OPEN']:
            raise ValueError(f'{key}: supported sections are CIRCULAR and RECT_OPEN. Other shapes are not silently approximated.')
        kind = 'pipe' if cross[1].upper() == 'CIRCULAR' else 'channel'
        p = {'id': key, 'kind': kind, 'from_node': row[1], 'to_node': row[2],
             'length_m': number(row, 3, key)*length, 'roughness': number(row, 4, key),
             'inlet_offset_m': number(row, 5, key, 0)*length,
             'outlet_offset_m': number(row, 6, key, 0)*length, 'native_swmm': True}
        if kind == 'pipe':
            p['diameter_m'] = number(cross, 2, key)*length
        else:
            p.update(depth_m=number(cross, 2, key)*length, width_m=number(cross, 3, key)*length)
        a, b = nodes[row[1]]['geometry'], nodes[row[2]]['geometry']
        geom = {'type': 'LineString', 'coordinates': [a['coordinates'], *vertices.get(key, []), b['coordinates']]} if a and b else None
        features.append({'type': 'Feature', 'geometry': geom, 'properties': p})
    for row in s.get('SUBCATCHMENTS', []):
        key = row[0]
        if len(row) < 7:
            raise ValueError(f'{key}: incomplete subcatchment.')
        sub = subareas.get(key)
        if not sub or len(sub) < 6:
            raise ValueError(f'{key}: missing or incomplete [SUBAREAS] parameters.')
        points = polygons.get(key)
        if points and points[0] != points[-1]:
            points = [*points, points[0]]
        geom = {'type': 'Polygon', 'coordinates': [points]} if points else None
        repair = None
        if geom:
            original = shape(geom)
            if not original.is_valid and original.area > 0:
                fixed = make_valid(original)
                delta = abs(fixed.area-original.area)/original.area
                if fixed.geom_type in ['Polygon','MultiPolygon'] and fixed.is_valid and not fixed.is_empty and delta <= 1e-8:
                    geom = mapping(fixed)
                    repair = {'method':'make_valid linework','relative_area_change':delta,
                              'scope':'map geometry only; original SWMM input and hydraulic area unchanged'}
        p = {'id': key, 'kind': 'catchment', 'outlet_node': row[2],
             'area_m2': number(row, 3, key)*(4046.8564224 if units in US_UNITS else 10000),
             'impervious_pct': number(row, 4, key), 'width_m': number(row, 5, key)*length,
             'slope_pct': number(row, 6, key), 'n_imperv': number(sub, 1, key),
             'n_perv': number(sub, 2, key), 'dstore_imperv_mm': number(sub, 3, key)*rain,
             'dstore_perv_mm': number(sub, 4, key)*rain, 'native_swmm': True,
             'infiltration_method': options.get('INFILTRATION', 'HORTON'),
             'native_infiltration': infiltration.get(key, [key])[1:],
             'model_assumptions': {'parameters': 'preserved from original SWMM input'}}
        if repair:p['map_geometry_repair']=repair
        features.append({'type': 'Feature', 'geometry': geom, 'properties': p})
    # SWMM uses separate namespaces; a node and conduit can both be called 1.
    # Stable Gauge keys prevent collisions without modifying source hydraulics.
    def asset(prefix, value):
        cleaned = re.sub(r'[^A-Za-z0-9_-]', '_', value)
        suffix = '_'+hashlib.sha256(value.encode()).hexdigest()[:8] if cleaned != value else ''
        return prefix+cleaned[:45]+suffix
    for f in features:
        p = f['properties']
        p['swmm_id'] = p['id']
        prefix = 'N_' if p['kind'] in ['junction', 'storage', 'outfall'] else 'C_' if p['kind'] == 'catchment' else 'L_'
        p['id'] = asset(prefix, p['id'])
        for field in ['from_node', 'to_node', 'outlet_node']:
            if field in p:
                p[field] = asset('N_', p[field])
    if not 1 <= len(features) <= 5000 or len(nodes) > 1500:
        raise ValueError('Native import is limited to 5,000 assets and 1,500 nodes per model.')
    native = {'version': 1, 'input_text': text, 'input_sha256': hashlib.sha256(data).hexdigest(),
              'flow_units': units, 'length_to_m': length, 'flow_to_m3s': FLOW_TO_SI[units],
              'rainfall_to_mm': rain, 'coordinate_mode': 'unresolved', 'options': options}
    columns = sorted({k for f in features for k in f['properties']})
    return {'type': 'FeatureCollection', 'features': features, 'gauge_model': native}, columns


def georeference(raw, source_crs, coordinate_mode, area):
    out = deepcopy(raw)
    model = out['gauge_model']
    if coordinate_mode not in ['source_crs', 'schematic_fit']:
        raise ValueError('Select source coordinates or explicit schematic placement.')
    if coordinate_mode == 'schematic_fit':
        # This changes display coordinates only. Native hydraulic lengths remain intact.
        bounds = shape(area).bounds
        xy = [f['geometry']['coordinates'] for f in out['features'] if f['properties']['kind'] in ['junction', 'storage', 'outfall'] and f['geometry']]
        if not xy:
            raise ValueError('No node coordinates exist. Provide node coordinates before importing this model.')
        minx, miny = min(x[0] for x in xy), min(x[1] for x in xy)
        dx, dy = max(x[0] for x in xy)-minx, max(x[1] for x in xy)-miny
        if dx == 0 and dy == 0:
            raise ValueError('Model coordinates have no spatial extent.')
        scale = min((bounds[2]-bounds[0])*.8/(dx or 1), (bounds[3]-bounds[1])*.8/(dy or 1))
        x0 = (bounds[0]+bounds[2])/2-(minx+dx/2)*scale
        y0 = (bounds[1]+bounds[3])/2-(miny+dy/2)*scale
        project = lambda x, y, z=None: (x*scale+x0, y*scale+y0)
    else:
        try:
            crs = CRS.from_user_input(source_crs)
            project = Transformer.from_crs(crs, 'EPSG:4326', always_xy=True).transform
        except Exception as exc:
            raise ValueError('Provide the actual source CRS, for example EPSG:32643. Local schematic XY needs explicit schematic placement.') from exc
    for f in out['features']:
        if f['geometry']:
            try:
                f['geometry'] = mapping(transform(project, shape(f['geometry'])))
            except Exception as exc:
                raise ValueError('Coordinate transformation failed; verify source CRS.') from exc
    model.update(coordinate_mode=coordinate_mode, source_crs=source_crs if coordinate_mode == 'source_crs' else None,
                 spatial_quality='schematic visualization only' if coordinate_mode == 'schematic_fit' else 'declared source CRS; not independently surveyed')
    return out


def render_sections(s):
    def token(value):
        value = str(value)
        return '"'+value.replace('"', '')+'"' if any(c.isspace() for c in value) else value
    return '\n'.join('['+name+']\n'+'\n'.join(' '.join(map(token, row)) for row in rows)+'\n' for name, rows in s.items())


def build_native(network, load=None):
    native = network['gauge_model']
    text = native['input_text']
    s = sections(text)  # Recheck the worker boundary too.
    if load is None:
        return text
    # Explicit Gauge loads replace imported rainfall and point inflow, while all
    # pipe/storage/runoff parameters and solver choices remain unchanged.
    source_options = native['options']
    source_start=source_options.get('START_DATE','01/01/2026')+' '+source_options.get('START_TIME','00:00:00')
    for fmt in ['%m/%d/%Y %H:%M:%S','%m/%d/%Y %H:%M']:
        try:
            start=datetime.strptime(source_start,fmt)
            break
        except ValueError:continue
    else:
        raise ValueError('Native model START_DATE and START_TIME must use MM/DD/YYYY and HH:MM[:SS].')
    finish = start+timedelta(seconds=load['duration_s'])
    options = OrderedDict((row[0].upper(), row[1:]) for row in s['OPTIONS'])
    for name, value in {'START_DATE': start.strftime('%m/%d/%Y'), 'START_TIME': start.strftime('%H:%M:%S'),
                        'REPORT_START_DATE': start.strftime('%m/%d/%Y'), 'REPORT_START_TIME': start.strftime('%H:%M:%S'),
                        'END_DATE': finish.strftime('%m/%d/%Y'), 'END_TIME': finish.strftime('%H:%M:%S'),
                        'REPORT_STEP': '00:01:00', 'WET_STEP': '00:00:10'}.items():
        options[name] = [value]
    s['OPTIONS'] = [[key, *values] for key, values in options.items()]
    used = {row[0] for rows in s.values() for row in rows}
    prefix = 'GAUGE'
    while any(key.startswith(prefix) for key in used):
        prefix += '_'
    rain_name, gage = prefix+'_RAIN', prefix+'_RG'
    s['RAINGAGES'] = [[gage, 'INTENSITY', '00:00:01', 1, 'TIMESERIES', rain_name]]
    for row in s.get('SUBCATCHMENTS', []):
        row[1] = gage
    rows = []
    profile = load['rainfall']['samples'] if load.get('rainfall') else [{'time_s': 0, 'value': 0}]
    index = 0
    for second in range(math.ceil(load['duration_s'])+1):
        while index+1 < len(profile) and second >= profile[index+1]['time_s']:
            index += 1
        t = start+timedelta(seconds=second)
        rows.append([rain_name, t.strftime('%m/%d/%Y'), t.strftime('%H:%M:%S'), profile[index]['value']/native['rainfall_to_mm']])
    s['INFLOWS'] = []
    source_ids = {f['properties']['id']: f['properties']['swmm_id'] for f in network['features']}
    for i, point in enumerate(load.get('point_inflows', [])):
        name = prefix+'_IN'+str(i)
        s['INFLOWS'].append([source_ids[point['target_node_id']], 'FLOW', name, 'FLOW', 1, 1, 0])
        for j, sample in enumerate(point['samples']):
            entries = [(sample['time_s'], sample['value'])]
            if j and sample['time_s'] >= 1:
                entries.insert(0, (sample['time_s']-1, point['samples'][j-1]['value']))
            for second, value in entries:
                t = start+timedelta(seconds=second)
                rows.append([name, t.strftime('%m/%d/%Y'), t.strftime('%H:%M:%S'), value/native['flow_to_m3s']])
    # Preserve source time series referenced by outfall stages/evaporation.
    s['TIMESERIES'] = [*s.get('TIMESERIES', []), *rows]
    s['REPORT'] = [['INPUT', 'NO'], ['CONTROLS', 'NO'], ['SUBCATCHMENTS', 'ALL'], ['NODES', 'ALL'], ['LINKS', 'ALL']]
    return render_sections(s)


def validate_native(raw, area, source_note, source_label='Imported'):
    """Validate a previously parsed native model without replacing its parameters."""
    from .domain import geometry, num, GEOD
    out = deepcopy(raw)
    model = out['gauge_model']
    sections(model['input_text'])
    if model.get('coordinate_mode') == 'unresolved':
        raise ValueError('Resolve the model CRS or explicitly select schematic placement.')
    bounds = geometry(area, 'Polygon')
    errors, warnings, seen = [], [], set()
    nodes = {f['properties']['id']: f for f in out['features'] if f['properties']['kind'] in ['junction', 'outfall', 'storage']}
    links = [f for f in out['features'] if f['properties']['kind'] in ['pipe', 'channel']]
    catches = [f for f in out['features'] if f['properties']['kind'] == 'catchment']
    # Map coverage must not remove real hydraulic connections from this graph.
    adjacency = {}
    for feature in links:
        edge=feature['properties'];start,end=edge.get('from_node'),edge.get('to_node')
        if start in nodes and end in nodes and start!=end:
            adjacency.setdefault(start,[]).append(end)
            adjacency.setdefault(end,[]).append(start)
    for f in out['features']:
        p = f['properties']; key = p['id']; kind = p['kind']
        p.update(source_label=source_label, source_note=source_note,
                 spatial_quality=model['spatial_quality'])
        try:
            if key in seen or not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', key):
                raise ValueError('Asset ID is duplicated or unsupported.')
            seen.add(key)
            if f['geometry'] is not None:
                g = geometry(f['geometry'], 'Point' if kind in ['junction', 'outfall', 'storage'] else None if kind == 'catchment' else 'LineString')
                if kind=='catchment' and g.geom_type not in ['Polygon','MultiPolygon']:
                    raise ValueError('Catchment map geometry must be Polygon or MultiPolygon.')
                if not bounds.buffer(1e-7).covers(g):
                    raise ValueError('Model geometry lies outside the saved study area. Use the actual model extent or explicit schematic placement.')
            elif kind != 'catchment':
                raise ValueError('Node/link coordinates are required for map placement.')
            else:
                warnings.append({'element': key, 'message': 'No catchment map polygon supplied; declared hydraulic area is preserved and no polygon is invented.'})
            if kind in ['junction', 'storage', 'outfall']:
                num(p['invert_m'], 'invert_m', -1000, 10000)
                num(p['max_depth_m'], 'max_depth_m', 0, 1000)
            elif kind in ['pipe', 'channel']:
                if p['from_node'] not in nodes or p['to_node'] not in nodes or p['from_node'] == p['to_node']:
                    raise ValueError('Conduit endpoints must reference distinct nodes.')
                num(p['length_m'], 'length_m', .01, 1e7)
                num(p['roughness'], 'roughness', .001, 1)
                for field in (['diameter_m'] if kind == 'pipe' else ['width_m', 'depth_m']):
                    num(p[field], field, .001, 1000)
                p['slope'] = (nodes[p['from_node']]['properties']['invert_m']-nodes[p['to_node']]['properties']['invert_m'])/p['length_m']
                if p['slope'] <= 0:
                    warnings.append({'element': key, 'message': 'Non-positive invert slope retained from source; original routing settings govern reverse/pressurized flow.'})
                if model['coordinate_mode'] != 'schematic_fit' and f['geometry']:
                    for coordinate, node_id in [(g.coords[0], p['from_node']), (g.coords[-1], p['to_node'])]:
                        if abs(GEOD.inv(*coordinate[:2], *nodes[node_id]['geometry']['coordinates'][:2])[2]) > 2:
                            raise ValueError('Conduit map endpoint does not match its referenced node within 2 m.')
            elif kind == 'catchment':
                if p.get('map_geometry_repair'):
                    warnings.append({'element':key,'message':'Self-touching map rings repaired without changing their area. Original SWMM input and declared hydraulic area are unchanged.'})
                if p['outlet_node'] not in nodes:
                    raise ValueError('Subcatchment outlet must reference a supported node; cascaded subcatchment routing is not supported.')
                num(p['area_m2'], 'area_m2', .001, 1e10)
                num(p['impervious_pct'], 'impervious_pct', 0, 100)
                num(p['width_m'], 'width_m', .001, 1e7)
                num(p['slope_pct'], 'slope_pct', 0, 1000)
        except (ValueError, TypeError, KeyError) as exc:
            errors.append({'element': key, 'message': str(exc)})
    outlets = [key for key, f in nodes.items() if f['properties']['kind'] == 'outfall']
    if not outlets or not links:
        errors.append({'element': 'network', 'message': 'A connected network with an outfall and conduits is required.'})
    reachable, todo = set(), list(outlets)
    while todo:
        key = todo.pop()
        if key not in reachable:
            reachable.add(key); todo.extend(adjacency.get(key, []))
    for key in nodes:
        if key not in reachable:
            errors.append({'element': key, 'message': 'Node has no hydraulic connection to any outfall.'})
    warnings.append({'element': 'network', 'message': 'Original SWMM hydraulic parameters, storage, lengths and solver options are preserved. Gauge loads replace source rainfall and node inflows.'})
    if model['coordinate_mode'] == 'schematic_fit':
        warnings.append({'element': 'network', 'message': 'Map placement is schematic, not a surveyed geographical location. Hydraulic lengths and areas remain from the source model.'})
    if source_label == 'Estimated':
        warnings.append({'element': 'network', 'message': 'Generated infrastructure and hydraulic parameters are estimated; open geographical data does not establish actual underground drainage.'})
    if model.get('extent_review'):
        r=model['extent_review']
        warnings.append({'element':'network','message':f"Study area explicitly extended from {r['previous_area_m2']/1e6:.3f} to {r['adopted_area_m2']/1e6:.3f} km² to retain the actual model extent. No assets were moved or clipped."})
    return out, {'errors': errors, 'warnings': warnings, 'counts': {'nodes': len(nodes), 'links': len(links), 'catchments': len(catches)}}
