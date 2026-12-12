"""Scenario comparison (FR-21, FR-22, BR-7).

Pure functions: decide whether runs may be compared, then compare their stored
results asset by asset. A comparison is only meaningful when every run shares the
same baseline network, the same load revision and the same metric policy; anything
else is refused with the reason, never silently compared.
"""
import io
import json

POLICY = 'gauge-compare-v1'
STATUS_RANK = {'Within capacity': 0, 'Near capacity': 1, 'Overloaded': 2}
# Overflow differences smaller than this are reported as unchanged (solver noise).
OVERFLOW_TOLERANCE_M3 = 0.5
OVERFLOW_TOLERANCE_REL = 0.01
DEPTH_TOLERANCE_M = 0.01
MAX_SCENARIOS = 4


def compatibility(baseline, scenarios):
    """Return a list of reasons the runs cannot be compared (empty = compatible).

    ``baseline`` and each scenario are dicts with run fields:
    id, state, project_id, scenario_revision_id, baseline_version_id, load_id, manifest.
    """
    reasons = []
    if not scenarios:
        reasons.append('Choose at least one scenario run.')
    if len(scenarios) > MAX_SCENARIOS:
        reasons.append(f'Compare at most {MAX_SCENARIOS} scenario runs at once.')
    if len({s['id'] for s in scenarios}) != len(scenarios):
        reasons.append('The same scenario run is selected twice.')
    if baseline['scenario_revision_id']:
        reasons.append('The reference run must be a baseline run, not a scenario run.')
    for run in [baseline] + scenarios:
        label = 'Baseline run' if run is baseline else f'Run {run["id"][:8]}'
        if run['state'] != 'SUCCEEDED':
            reasons.append(f'{label} has not completed successfully.')
        if run['project_id'] != baseline['project_id']:
            reasons.append(f'{label} belongs to another project.')
    for run in scenarios:
        label = f'Run {run["id"][:8]}'
        if not run['scenario_revision_id']:
            reasons.append(f'{label} is not a scenario run.')
        if run['baseline_version_id'] != baseline['baseline_version_id']:
            reasons.append(f'{label} uses a different baseline network version.')
        if run['load_id'] != baseline['load_id'] or run['manifest'].get('load_hash') != baseline['manifest'].get('load_hash'):
            reasons.append(f'{label} uses a different load.')
        if run['manifest'].get('metric_policy') != baseline['manifest'].get('metric_policy'):
            reasons.append(f'{label} was assessed with a different capacity policy.')
    return reasons


def _overflow_changed(base, scen):
    diff = (scen or 0) - (base or 0)
    return abs(diff) > max(OVERFLOW_TOLERANCE_M3, OVERFLOW_TOLERANCE_REL * abs(base or 0)), diff


def asset_outcome(base, scen):
    """better / worse / unchanged for one asset, by capacity status, then overflow, then depth."""
    rank_diff = STATUS_RANK[scen['capacity_status']] - STATUS_RANK[base['capacity_status']]
    if rank_diff:
        return 'better' if rank_diff < 0 else 'worse'
    changed, diff = _overflow_changed(base.get('overflow_volume_m3'), scen.get('overflow_volume_m3'))
    if changed:
        return 'better' if diff < 0 else 'worse'
    depth = scen['max_depth_m'] - base['max_depth_m']
    if abs(depth) > DEPTH_TOLERANCE_M and base['capacity_status'] != 'Within capacity':
        return 'better' if depth < 0 else 'worse'
    return 'unchanged'


def _delta(a, b):
    return None if a is None or b is None else b - a


def compare(baseline_result, scenario_results, scenario_info, kinds):
    """Compare stored run results.

    scenario_info: per scenario run, {run_id, scenario_id, scenario_name, revision, total_cost, interventions}.
    kinds: asset id -> kind, from the baseline network.
    """
    base_elements, base_summary = baseline_result['elements'], baseline_result['summary']
    scenarios = []
    for result, info in zip(scenario_results, scenario_info):
        rows, counts = [], {'better': 0, 'worse': 0, 'unchanged': 0, 'new': 0}
        for asset, scen in result['elements'].items():
            base = base_elements.get(asset)
            if base is None:
                outcome = 'new'
            else:
                outcome = asset_outcome(base, scen)
            counts[outcome] += 1
            rows.append({'id': asset, 'kind': kinds.get(asset, 'proposed'), 'outcome': outcome,
                         'status': {'baseline': base['capacity_status'] if base else None, 'scenario': scen['capacity_status']},
                         'overflow_volume_m3': {'baseline': base.get('overflow_volume_m3') if base else None, 'scenario': scen.get('overflow_volume_m3'),
                                                'delta': _delta(base.get('overflow_volume_m3') if base else None, scen.get('overflow_volume_m3'))},
                         'max_depth_m': {'baseline': base['max_depth_m'] if base else None, 'scenario': scen['max_depth_m'],
                                         'delta': _delta(base['max_depth_m'] if base else None, scen['max_depth_m'])},
                         'peak_flow_m3s': {'baseline': base['peak_flow_m3s'] if base else None, 'scenario': scen['peak_flow_m3s'],
                                           'delta': _delta(base['peak_flow_m3s'] if base else None, scen['peak_flow_m3s'])}})
        order = {'worse': 0, 'better': 1, 'new': 2, 'unchanged': 3}
        rows.sort(key=lambda r: (order[r['outcome']], -abs(r['overflow_volume_m3']['delta'] or 0), r['id']))
        s = result['summary']
        reduction = base_summary['overflow_volume_m3'] - s['overflow_volume_m3']
        cost = info['total_cost']
        per_m3 = cost['total'] / reduction if cost.get('available') and cost.get('total') is not None and reduction > OVERFLOW_TOLERANCE_M3 else None
        scenarios.append({**{k: info[k] for k in ['run_id', 'scenario_id', 'scenario_name', 'revision', 'interventions']},
                          'summary': {'verdict': s['verdict'], 'overflow_volume_m3': s['overflow_volume_m3'], 'overflow_point_count': s['overflow_point_count'],
                                      'peak_depth_m': s['peak_depth_m'], 'first_overflow_s': s['first_overflow_s'],
                                      'overflow_reduction_m3': reduction,
                                      'overflow_reduction_pct': 100 * reduction / base_summary['overflow_volume_m3'] if base_summary['overflow_volume_m3'] > 1e-9 else None,
                                      'overflow_points_change': s['overflow_point_count'] - base_summary['overflow_point_count'],
                                      'first_overflow_delay_s': _delta(base_summary['first_overflow_s'], s['first_overflow_s'])},
                          'cost': {**cost, 'per_m3_overflow_reduced': per_m3},
                          'asset_counts': counts, 'assets': rows})
    return {'policy': POLICY,
            'tolerances': {'overflow_m3': OVERFLOW_TOLERANCE_M3, 'overflow_relative': OVERFLOW_TOLERANCE_REL, 'depth_m': DEPTH_TOLERANCE_M},
            'baseline': {'verdict': base_summary['verdict'], 'overflow_volume_m3': base_summary['overflow_volume_m3'],
                         'overflow_point_count': base_summary['overflow_point_count'], 'peak_depth_m': base_summary['peak_depth_m'],
                         'first_overflow_s': base_summary['first_overflow_s']},
            'scenarios': scenarios,
            'notes': ['Simulated planning estimates under one load; not a guarantee of performance.',
                      'Outcome per asset: capacity status first, then overflow volume, then peak depth (for assets already near or over capacity).',
                      'A cost shown as unavailable means no sourced unit rate exists in the catalogue; it is never treated as zero.']}


def _num(value, unit='', digits=1):
    return 'None' if value is None else f'{value:,.{digits}f}{(" " + unit) if unit else ""}'


def pdf(view, project_name, font_dir):
    """Comparison report (FR-22): inputs, per-scenario summary, worst/best assets, cost, reproducibility."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from xml.sax.saxutils import escape
    if 'GaugeSans' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('GaugeSans', str(font_dir / 'DejaVuSans.ttf')))
        pdfmetrics.registerFont(TTFont('GaugeSansBold', str(font_dir / 'DejaVuSans-Bold.ttf')))
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        style.fontName = 'GaugeSansBold' if style.name in ['Title', 'Heading1', 'Heading2', 'Heading3'] else 'GaugeSans'
        style.textColor = colors.HexColor('#203d49')
    styles['BodyText'].fontSize = 9
    styles['BodyText'].leading = 13
    story = []

    def para(text, style='BodyText'):
        story.append(Paragraph(escape(str(text)), styles[style]))
        story.append(Spacer(1, 7))

    def table(rows, widths):
        head = styles['BodyText'].clone('TableHead', fontName='GaugeSansBold', textColor=colors.white)
        cells = [[Paragraph(escape(str(c)), head if i == 0 else styles['BodyText']) for c in row] for i, row in enumerate(rows)]
        t = Table(cells, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#173d4b')), ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                               ('GRID', (0, 0), (-1, -1), .4, colors.HexColor('#d9d9d9')), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                               ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5)]))
        story.append(t)
        story.append(Spacer(1, 10))

    data, m = view['result'], view['manifest']
    para('Gauge scenario comparison', 'Title')
    para(project_name, 'Heading1')
    para(f'Comparison {view["id"]} | Generated {view["created_at"]}')
    para('Simulated estimates for planning. This report does not certify engineering safety. Engineering review is required before construction.')
    para('Shared inputs', 'Heading2')
    para(f'Baseline network version {m["baseline_network_version"]} (SHA256 {m["baseline_network_digest"]}). Load "{m["load_name"]}" revision {m["load_revision"]} (SHA256 {m["load_hash"]}). Capacity policy {m["metric_policy"]}.')
    para('Network-wide results', 'Heading2')
    b = data['baseline']
    rows = [['', 'Verdict', 'Overflow volume', 'Overflow points', 'Peak depth', 'Overflow reduced', 'Cost']]
    rows.append(['Baseline', b['verdict'], _num(b['overflow_volume_m3'], 'm³'), b['overflow_point_count'], _num(b['peak_depth_m'], 'm', 2), '—', '—'])
    for s in data['scenarios']:
        sm, c = s['summary'], s['cost']
        cost = f'{c["currency"]} {c["total"]:,.0f}' if c.get('available') and c.get('total') is not None else 'Unavailable'
        pct = f' ({sm["overflow_reduction_pct"]:.1f}%)' if sm['overflow_reduction_pct'] is not None else ''
        rows.append([f'{s["scenario_name"]} r{s["revision"]}', sm['verdict'], _num(sm['overflow_volume_m3'], 'm³'), sm['overflow_point_count'],
                     _num(sm['peak_depth_m'], 'm', 2), _num(sm['overflow_reduction_m3'], 'm³') + pct, cost])
    table(rows, [120, 85, 95, 70, 70, 120, 90])
    for s in data['scenarios']:
        para(f'{s["scenario_name"]} — revision {s["revision"]}', 'Heading2')
        for i, item in enumerate(s['interventions'], 1):
            para(f'{i}. {item["type_code"].replace("_", " ")} — targets {json.dumps(item["targets"])}, parameters {json.dumps(item["params"])}')
        k = s['asset_counts']
        para(f'Assets better: {k["better"]} | worse: {k["worse"]} | unchanged: {k["unchanged"]} | new: {k["new"]}')
        changed = [r for r in s['assets'] if r['outcome'] != 'unchanged'][:25]
        if changed:
            rows = [['Asset', 'Outcome', 'Status baseline → scenario', 'Overflow change', 'Peak depth change']]
            rows += [[r['id'], r['outcome'], f'{r["status"]["baseline"] or "—"} → {r["status"]["scenario"]}',
                      _num(r['overflow_volume_m3']['delta'], 'm³'), _num(r['max_depth_m']['delta'], 'm', 3)] for r in changed]
            table(rows, [90, 70, 220, 120, 120])
    para('Method and limits', 'Heading2')
    for note in data['notes']:
        para(note)
    para('Reproducibility', 'Heading2')
    para(json.dumps(m))
    stream = io.BytesIO()
    SimpleDocTemplate(stream, pagesize=landscape(A4), title='Gauge scenario comparison', leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=40).build(story)
    stream.seek(0)
    return stream
