"""Scenario engine: pure intervention translators and connectivity (FR-19, FR-20).

A translator takes a network payload and one intervention draft and returns a NEW
payload plus a diff. It never mutates its input, so the accepted baseline stays
untouched (BR-1). Both supported payload shapes are handled:

* GIS payloads (GeoJSON/CSV import): feature properties are the hydraulic source.
* Native SWMM payloads (``gauge_model``): the stored SWMM input text is the
  hydraulic source, so the matching section rows are edited too (unit-aware),
  and feature properties are kept in step for display and result metrics.

The edited payload is then re-validated by the same rules as an upload
(``domain.validate_network``), so an impossible change never reaches the solver.
"""
import copy
import hashlib
import math
import re

from . import domain

NEW_LINK_PREFIX = 'SCN_P'


class InterventionError(ValueError):
    pass


# ----------------------------------------------------------------- helpers

def _props(payload):
    return {f['properties']['id']: f['properties'] for f in payload['features']}


def _feature(payload, asset_id):
    for f in payload['features']:
        if f['properties']['id'] == asset_id:
            return f
    raise InterventionError(f'{asset_id}: asset not found in this network.')


def _require(props, asset_id, kinds, role):
    p = props.get(asset_id)
    if p is None:
        raise InterventionError(f'{asset_id}: {role} not found in this network.')
    if p['kind'] not in kinds:
        raise InterventionError(f'{asset_id}: {role} must be a {" or ".join(kinds)}, not a {p["kind"]}.')
    return p


def _native(payload):
    return payload.get('gauge_model')


def _edit_native(payload, editor):
    """Apply ``editor(sections, length_to_m)`` to the native SWMM text in place."""
    from .swmm_input import sections, render_sections
    model = payload['gauge_model']
    s = sections(model['input_text'])
    editor(s, model.get('length_to_m', 1.))
    text = render_sections(s)
    model.setdefault('baseline_input_sha256', model['input_sha256'])
    model['input_text'] = text
    model['input_sha256'] = hashlib.sha256(text.encode()).hexdigest()


def _row(s, section, swmm_id):
    for row in s.get(section, []):
        if row[0] == swmm_id:
            return row
    raise InterventionError(f'{swmm_id}: no [{section}] row in the SWMM model.')


def _fmt(value):
    return repr(round(float(value), 9))


def check_params(params, item):
    """Exact parameter set, numeric, within the catalogue limits (FR-19, MAIN-2)."""
    spec = {p['name']: p for p in item['parameters']}
    unknown = set(params) - set(spec)
    if unknown:
        raise InterventionError(f'Unknown parameter(s) for {item["type_code"]}: {", ".join(sorted(unknown))}.')
    clean = {}
    for name, p in spec.items():
        if name not in params:
            raise InterventionError(f'{p["label"]} is required.')
        try:
            value = float(params[name])
        except (TypeError, ValueError):
            raise InterventionError(f'{p["label"]}: enter a number.')
        if not math.isfinite(value) or value < p['min'] or value > p['max']:
            unit = f' {p["unit"]}' if p['unit'] else ''
            raise InterventionError(f'{p["label"]}: allowed range is {p["min"]} to {p["max"]}{unit}.')
        clean[name] = value
    return clean


# ----------------------------------------------------------------- translators

def _set_diameter(out, link_id, new_d):
    p = _props(out)[link_id]
    old = p['diameter_m']
    p['diameter_m'] = new_d
    if _native(out):
        def edit(s, length):
            _row(s, 'XSECTIONS', p['swmm_id'])[2] = _fmt(new_d / length)
        _edit_native(out, edit)
    return old


def pipe_enlarge(net, targets, params):
    out = copy.deepcopy(net)
    link = _require(_props(out), targets.get('link_id'), ['pipe'], 'Pipe')
    new_d = params['new_diameter_m']
    if new_d <= link['diameter_m'] + 1e-9:
        raise InterventionError(f'{link["id"]}: new diameter must be larger than the current {link["diameter_m"]:.3f} m.')
    old = _set_diameter(out, link['id'], new_d)
    return out, {'changed': [{'id': link['id'], 'field': 'diameter_m', 'from': old, 'to': new_d}], 'added': [], 'removed': []}


def partial_blockage(net, targets, params):
    out = copy.deepcopy(net)
    link = _require(_props(out), targets.get('link_id'), ['pipe'], 'Pipe')
    fraction = params['blocked_fraction']
    # Keep the open flow area equal to (1 - fraction) of the original circle.
    effective = link['diameter_m'] * math.sqrt(1 - fraction)
    old = _set_diameter(out, link['id'], effective)
    return out, {'changed': [{'id': link['id'], 'field': 'diameter_m', 'from': old, 'to': effective,
                              'note': f'{fraction:.0%} of flow area blocked; equivalent open diameter'}],
                 'added': [], 'removed': []}


def storage_tank(net, targets, params):
    out = copy.deepcopy(net)
    node = _require(_props(out), targets.get('node_id'), ['junction'], 'Junction')
    area, depth = params['area_m2'], params['depth_m']
    old_depth = node['max_depth_m']
    node.update(kind='storage', max_depth_m=depth, storage_area_m2=area)
    if _native(out):
        def edit(s, length):
            row = _row(s, 'JUNCTIONS', node['swmm_id'])
            s['JUNCTIONS'].remove(row)
            surcharge = row[4] if len(row) > 4 else '0'
            # Name Elev MaxDepth InitDepth FUNCTIONAL A B C SurDepth Fevap (constant plan area C).
            s.setdefault('STORAGE', []).append([row[0], row[1], _fmt(depth / length), row[3] if len(row) > 3 else '0',
                                                'FUNCTIONAL', '0', '0', _fmt(area / length ** 2), surcharge, '0'])
        _edit_native(out, edit)
    return out, {'changed': [{'id': node['id'], 'field': 'kind', 'from': 'junction', 'to': 'storage'},
                             {'id': node['id'], 'field': 'max_depth_m', 'from': old_depth, 'to': depth},
                             {'id': node['id'], 'field': 'storage_area_m2', 'from': None, 'to': area}],
                 'added': [], 'removed': []}


def permeable_surface(net, targets, params):
    out = copy.deepcopy(net)
    c = _require(_props(out), targets.get('catchment_id'), ['catchment'], 'Catchment')
    treated = params['treated_area_m2']
    impervious_area = c['area_m2'] * c['impervious_pct'] / 100
    if treated > impervious_area + 1e-6:
        raise InterventionError(f'{c["id"]}: treated area {treated:.0f} m² exceeds the catchment impervious area {impervious_area:.0f} m².')
    old = c['impervious_pct']
    new = max(old - 100 * treated / c['area_m2'], 0.0)
    c['impervious_pct'] = new
    if _native(out):
        def edit(s, length):
            _row(s, 'SUBCATCHMENTS', c['swmm_id'])[4] = _fmt(new)
        _edit_native(out, edit)
    return out, {'changed': [{'id': c['id'], 'field': 'impervious_pct', 'from': old, 'to': new}], 'added': [], 'removed': []}


def next_link_id(net):
    used = set(_props(net))
    if _native(net):
        used |= {p.get('swmm_id') for p in _props(net).values()}
    n = 1
    while f'{NEW_LINK_PREFIX}{n}' in used or f'L_{NEW_LINK_PREFIX}{n}' in used:
        n += 1
    return f'{NEW_LINK_PREFIX}{n}'


def new_pipe(net, targets, params):
    out = copy.deepcopy(net)
    props = _props(out)
    a = _require(props, targets.get('from_node'), ['junction', 'storage'], 'Start node')
    b = _require(props, targets.get('to_node'), ['junction', 'storage', 'outfall'], 'End node')
    if a['id'] == b['id']:
        raise InterventionError('Start and end node must be different.')
    for p in props.values():
        if p['kind'] in ['pipe', 'channel'] and {p['from_node'], p['to_node']} == {a['id'], b['id']}:
            raise InterventionError(f'{p["id"]} already connects {a["id"]} and {b["id"]}. Use pipe enlargement instead.')
    if a['invert_m'] <= b['invert_m']:
        raise InterventionError(f'A gravity pipe must run downhill: {a["id"]} invert {a["invert_m"]:.2f} m is not above {b["id"]} invert {b["invert_m"]:.2f} m.')
    fa, fb = _feature(out, a['id']), _feature(out, b['id'])
    if not fa['geometry'] or not fb['geometry']:
        raise InterventionError('Both nodes need map coordinates to place a new pipe.')
    model = _native(out)
    if model and model.get('coordinate_mode') == 'schematic_fit':
        raise InterventionError('This model uses schematic map placement, so a new pipe length cannot be measured from the map. Import the model with its real CRS.')
    line = [fa['geometry']['coordinates'][:2], fb['geometry']['coordinates'][:2]]
    length = abs(domain.GEOD.line_length([line[0][0], line[1][0]], [line[0][1], line[1][1]]))
    if length <= 0.01:
        raise InterventionError('The two nodes are at the same map position.')
    name = targets.get('new_link_id') or next_link_id(out)
    if not re.fullmatch(rf'{NEW_LINK_PREFIX}\d+', name):
        raise InterventionError('New pipe ID is assigned by the system.')
    d, n = params['diameter_m'], params['roughness']
    p = {'kind': 'pipe', 'from_node': a['id'], 'to_node': b['id'], 'diameter_m': d, 'roughness': n}
    if model:
        p.update(id='L_' + name, swmm_id=name, length_m=length, inlet_offset_m=0.0, outlet_offset_m=0.0, native_swmm=True)

        def edit(s, unit):
            s['CONDUITS'].append([name, a['swmm_id'], b['swmm_id'], _fmt(length / unit), _fmt(n), '0', '0', '0', '0'])
            s.setdefault('XSECTIONS', []).append([name, 'CIRCULAR', _fmt(d / unit), '0', '0', '0', '1'])
        _edit_native(out, edit)
    else:
        p['id'] = name
    out['features'].append({'type': 'Feature', 'geometry': {'type': 'LineString', 'coordinates': line}, 'properties': p})
    return out, {'changed': [], 'added': [p['id']], 'removed': [], 'assigned': {'new_link_id': name}}


TRANSLATORS = {
    'pipe_enlarge': pipe_enlarge,
    'new_pipe': new_pipe,
    'storage_tank': storage_tank,
    'permeable_surface': permeable_surface,
    'partial_blockage': partial_blockage,
}

TARGET_FIELDS = {'pipe': ['link_id'], 'node_pair': ['from_node', 'to_node'], 'junction': ['node_id'], 'catchment': ['catchment_id']}


# ----------------------------------------------------------------- engine

def apply_one(net, draft, item, area, source_note):
    """Translate + revalidate one intervention. Returns (payload, validation, diff, normalized draft)."""
    code = draft.get('type_code')
    if code not in TRANSLATORS or item is None:
        raise InterventionError(f'{code}: not an intervention type in this catalogue.')
    targets = {k: str(v) for k, v in (draft.get('targets') or {}).items()}
    allowed = TARGET_FIELDS[item['target_kind']] + (['new_link_id'] if code == 'new_pipe' else [])
    extra = set(targets) - set(allowed)
    if extra:
        raise InterventionError(f'Unexpected target field(s): {", ".join(sorted(extra))}.')
    missing = [k for k in TARGET_FIELDS[item['target_kind']] if not targets.get(k)]
    if missing:
        raise InterventionError(f'Select the {", ".join(missing)} for this intervention on the map.')
    params = check_params(draft.get('params') or {}, item)
    payload, diff = TRANSLATORS[code](net, targets, params)
    if diff.get('assigned'):
        targets.update(diff.pop('assigned'))
    normalized, report = domain.validate_network(payload, {}, area, source_note)
    if report['errors']:
        raise InterventionError('The changed network fails validation: ' + '; '.join(f'{e["element"]}: {e["message"]}' for e in report['errors'][:5]))
    return normalized, report, diff, {'type_code': code, 'targets': targets, 'params': params}


def mark(payload, interventions):
    """Label scenario assets on the map: new pipes Proposed, edited assets carry the change."""
    props = _props(payload)
    for index, item in enumerate(interventions):
        for asset in item['diff'].get('added', []):
            if asset in props:
                props[asset]['source_label'] = 'Proposed'
                props[asset]['scenario_change'] = {'index': index, 'type_code': item['type_code']}
        for change in item['diff'].get('changed', []):
            if change['id'] in props:
                props[change['id']]['scenario_change'] = {'index': index, 'type_code': item['type_code']}
    return payload


def quantity(item, payload, draft):
    """Quantity in the catalogue cost unit, from the validated changed network."""
    basis, params, targets = item['cost_basis'], draft['params'], draft['targets']
    props = _props(payload)
    if basis == 'per_metre_length':
        link = targets.get('link_id') or ('L_' + targets['new_link_id'] if _native(payload) else targets.get('new_link_id'))
        return props[link]['length_m']
    if basis == 'per_cubic_metre_volume':
        return params['area_m2'] * params['depth_m']
    if basis == 'per_square_metre_area':
        return params['treated_area_m2']
    return None


def cost_snapshot(item, payload, draft, catalogue_meta):
    q = quantity(item, payload, draft)
    available = item['unit_cost'] is not None and q is not None
    return {'quantity': q, 'unit': item['cost_unit'], 'cost_basis': item['cost_basis'], 'unit_cost': item['unit_cost'],
            'currency': catalogue_meta['currency'], 'cost_year': catalogue_meta['cost_year'],
            'total': q * item['unit_cost'] if available else None, 'available': available}


def build(baseline, drafts, items, catalogue_meta, area, source_note):
    """Replay an ordered intervention list on the baseline. Deterministic; baseline untouched."""
    net, report, applied = baseline, None, []
    for draft in drafts:
        item = items.get(draft.get('type_code'))
        net, report, diff, clean = apply_one(net, draft, item, area, source_note)
        applied.append({**clean, 'diff': diff, 'cost': cost_snapshot(item, net, clean, catalogue_meta)})
    if _native(net) and applied:
        from .swmm_check import verify_input
        from .swmm_input import build_native
        verify_input(build_native(net))
    return mark(net, applied), report, applied


# ----------------------------------------------------------------- FR-20

def affected(payload, diff):
    """Upstream/downstream assets connected to the changed assets (connectivity only)."""
    props = _props(payload)
    down, up = {}, {}
    for p in props.values():
        if p['kind'] in ['pipe', 'channel']:
            down.setdefault(p['from_node'], []).append((p['id'], p['to_node']))
            up.setdefault(p['to_node'], []).append((p['id'], p['from_node']))
    starts_down, starts_up, changed = set(), set(), set()
    for asset in [c['id'] for c in diff.get('changed', [])] + list(diff.get('added', [])):
        p = props.get(asset)
        if not p:
            continue
        changed.add(asset)
        if p['kind'] in ['pipe', 'channel']:
            starts_up.add(p['from_node']); starts_down.add(p['to_node'])
        elif p['kind'] == 'catchment':
            starts_down.add(p['outlet_node'])
        else:
            starts_up.add(asset); starts_down.add(asset)

    def walk(starts, graph):
        seen_nodes, seen_links, todo = set(), set(), list(starts)
        while todo:
            node = todo.pop()
            if node in seen_nodes:
                continue
            seen_nodes.add(node)
            for link, nxt in graph.get(node, []):
                seen_links.add(link)
                todo.append(nxt)
        return seen_nodes, seen_links

    dn, dl = walk(starts_down, down)
    un, ul = walk(starts_up, up)
    catch = lambda nodes: {p['id'] for p in props.values() if p['kind'] == 'catchment' and p['outlet_node'] in nodes}
    downstream = (dn | dl) - changed
    upstream = (un | ul | catch(un)) - changed
    return {'changed': sorted(changed), 'upstream': sorted(upstream), 'downstream': sorted(downstream),
            'basis': 'connectivity', 'note': 'Connected through the pipe network; this does not prove a hydraulic benefit.'}
