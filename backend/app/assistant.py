"""AI assistant (FR-23, FR-24, FR-25; CO-8, BR-4, BR-5).

The language model never edits anything and never produces hydraulic numbers:

* Commands (FR-23): the model may only choose one permitted catalogue action and
  fill its targets/parameters, ask a question, or decline. Its answer is parsed
  strictly and then run through the same scenario engine as the form, so an
  impossible proposal is caught before the user sees it. Nothing is saved until
  the user confirms (FR-24, BR-4).
* Explanations (FR-25): the model receives only stored values of one run and must
  cite that run. Every number in its answer is checked against those values; an
  answer with an unsupported number is replaced by a plain factual summary.

Any OpenAI-compatible chat endpoint works. Default: Groq.
"""
import json
import os
import re

import httpx

DEFAULT_BASE_URL = 'https://api.groq.com/openai/v1'
DEFAULT_MODEL = 'openai/gpt-oss-120b'
MAX_ASSETS_IN_PROMPT = 1500


class AssistantUnavailable(RuntimeError):
    pass


def config():
    return {'base_url': (os.getenv('GAUGE_LLM_BASE_URL') or DEFAULT_BASE_URL).rstrip('/'),
            'api_key': os.getenv('GAUGE_LLM_API_KEY') or os.getenv('GROQ_API_KEY') or '',
            'model': os.getenv('GAUGE_LLM_MODEL') or DEFAULT_MODEL}


def available():
    return bool(config()['api_key'])


def status():
    c = config()
    return {'configured': bool(c['api_key']), 'model': c['model'], 'endpoint_host': httpx.URL(c['base_url']).host}


def chat(messages, transport=None):
    """One JSON-mode chat completion. Raises AssistantUnavailable on any service problem."""
    c = config()
    if not c['api_key']:
        raise AssistantUnavailable('The AI service is not configured. Add GAUGE_LLM_API_KEY to the server settings; every other feature still works.')
    body = {'model': c['model'], 'messages': messages, 'temperature': 0, 'response_format': {'type': 'json_object'}}
    try:
        with httpx.Client(timeout=45, transport=transport) as client:
            r = client.post(c['base_url'] + '/chat/completions', json=body, headers={'Authorization': 'Bearer ' + c['api_key']})
    except httpx.HTTPError:
        raise AssistantUnavailable('The AI service could not be reached. Check the internet connection; every other feature still works.')
    if r.status_code in (401, 403):
        raise AssistantUnavailable('The AI service rejected the API key. Check GAUGE_LLM_API_KEY.')
    if r.status_code == 429:
        raise AssistantUnavailable('The AI service rate limit was reached. Wait a minute and try again.')
    if r.status_code >= 400:
        raise AssistantUnavailable(f'The AI service returned an error ({r.status_code}).')
    try:
        content = r.json()['choices'][0]['message']['content']
        return json.loads(content)
    except (KeyError, IndexError, TypeError, ValueError):
        raise AssistantUnavailable('The AI service returned an unreadable answer. Try rephrasing the request.')


# ------------------------------------------------------------------ FR-23 commands

def asset_index(payload):
    kinds = {}
    for f in payload['features']:
        p = f['properties']
        kinds.setdefault(p['kind'], []).append(p['id'])
    return kinds


def command_messages(message, history, catalogue_items, payload, interventions):
    actions = [{'type_code': i['type_code'], 'label': i['label'], 'target_kind': i['target_kind'],
                'targets': {'pipe': {'link_id': 'pipe id'}, 'node_pair': {'from_node': 'upstream node id', 'to_node': 'downstream node id'},
                            'junction': {'node_id': 'junction id'}, 'catchment': {'catchment_id': 'catchment id'}}[i['target_kind']],
                'parameters': [{k: p[k] for k in ['name', 'label', 'unit', 'min', 'max', 'default']} for p in i['parameters']]}
               for i in catalogue_items]
    assets = {k: v[:MAX_ASSETS_IN_PROMPT] for k, v in asset_index(payload).items()}
    system = (
        'You convert a drainage engineer\'s request into ONE permitted action for the Gauge scenario editor. '
        'Reply with a JSON object only, in exactly one of these shapes:\n'
        '{"kind":"proposal","type_code":"...","targets":{...},"params":{...},"message":"one sentence restating the change"}\n'
        '{"kind":"question","message":"what is missing or ambiguous"}\n'
        '{"kind":"decline","message":"why it is not supported"}\n'
        'Rules: use only the actions and asset IDs listed below, spelled exactly. Convert units to the parameter unit '
        '(e.g. 800 mm = 0.8 m). If an asset ID or a required target is missing or ambiguous, ask. If a parameter value is not '
        'given, leave it out (the system applies the catalogue default and shows it). If the request is not one of the actions '
        '(e.g. a canal, deleting assets, changing rainfall, running a simulation), decline. Never state hydraulic results or '
        'predictions; the simulation produces all numbers. Never claim a change is applied: the user must confirm it.\n'
        f'PERMITTED ACTIONS: {json.dumps(actions)}\n'
        f'ASSETS IN THE CURRENT SCENARIO NETWORK (by kind): {json.dumps(assets)}\n'
        f'INTERVENTIONS ALREADY IN THIS REVISION: {json.dumps(interventions)}')
    msgs = [{'role': 'system', 'content': system}]
    for h in history[-8:]:
        msgs.append({'role': 'assistant' if h['role'] == 'assistant' else 'user', 'content': h['content'][:2000]})
    msgs.append({'role': 'user', 'content': message})
    return msgs


TARGET_FIELDS = {'pipe': ['link_id'], 'node_pair': ['from_node', 'to_node'], 'junction': ['node_id'], 'catchment': ['catchment_id']}


def supported_actions_text(items):
    return 'Supported actions: ' + ', '.join(i['label'].lower() for i in items) + '.'


def parse_command(reply, items):
    """Strictly normalise a model reply. Returns (kind, message, proposal|None, defaulted)."""
    by_code = {i['type_code']: i for i in items}
    kind = reply.get('kind') if isinstance(reply, dict) else None
    message = str(reply.get('message') or '').strip()[:600] if isinstance(reply, dict) else ''
    if kind == 'question':
        return 'question', message or 'Which asset should this apply to?', None, []
    if kind == 'decline':
        return 'decline', (message or 'That request is not supported.') + ' ' + supported_actions_text(items), None, []
    if kind != 'proposal':
        return 'invalid', 'The assistant could not form a valid proposal. Please rephrase. ' + supported_actions_text(items), None, []
    item = by_code.get(reply.get('type_code'))
    if not item:
        return 'decline', 'That action is not in the catalogue. ' + supported_actions_text(items), None, []
    raw_targets = reply.get('targets') if isinstance(reply.get('targets'), dict) else {}
    targets = {k: str(raw_targets[k]).strip() for k in TARGET_FIELDS[item['target_kind']] if raw_targets.get(k) not in (None, '')}
    missing = [k for k in TARGET_FIELDS[item['target_kind']] if k not in targets]
    if missing:
        return 'question', f'Which {" and ".join(m.replace("_", " ") for m in missing)} should the {item["label"].lower()} use?', None, []
    raw_params = reply.get('params') if isinstance(reply.get('params'), dict) else {}
    params, defaulted = {}, []
    for p in item['parameters']:
        value = raw_params.get(p['name'])
        try:
            params[p['name']] = float(value)
        except (TypeError, ValueError):
            params[p['name']] = float(p['default'])
            defaulted.append(p['name'])
    return 'proposal', message, {'type_code': item['type_code'], 'targets': targets, 'params': params}, defaulted


# ------------------------------------------------------------------ FR-25 explanations

def run_facts(run, result, kinds, limit=12):
    """Only stored values of one run, rounded the way they may be quoted."""
    s = result['summary']
    elements = result['elements']
    worst = sorted(((k, m) for k, m in elements.items() if (m.get('overflow_volume_m3') or 0) > 1e-6),
                   key=lambda x: -x[1]['overflow_volume_m3'])[:limit]
    status_counts = {}
    for m in elements.values():
        status_counts[m['capacity_status']] = status_counts.get(m['capacity_status'], 0) + 1
    over = [k for k, m in elements.items() if m['capacity_status'] == 'Overloaded'][:limit]
    return {
        'run_id': run.id,
        'scenario_run': bool(run.scenario_revision_id),
        'verdict': s['verdict'],
        'overflow_volume_m3': round(s['overflow_volume_m3'], 1),
        'overflow_point_count': s['overflow_point_count'],
        'first_overflow_min': round(s['first_overflow_s'] / 60, 1) if s['first_overflow_s'] is not None else None,
        'peak_depth_m': round(s['peak_depth_m'], 2),
        'asset_status_counts': status_counts,
        'overloaded_assets': over,
        'largest_overflows': [{'id': k, 'kind': kinds.get(k), 'overflow_volume_m3': round(m['overflow_volume_m3'], 1),
                               'max_depth_m': round(m['max_depth_m'], 2), 'overflow_duration_min': round((m['overflow_duration_s'] or 0) / 60, 1),
                               'first_overflow_min': round(m['first_overflow_s'] / 60, 1) if m['first_overflow_s'] is not None else None}
                              for k, m in worst],
        'routing_continuity_error_pct': s.get('diagnostics', {}).get('routing_continuity_error_pct'),
    }


def explain_messages(question, facts):
    system = (
        'You explain stored drainage simulation results to a non-expert. Reply with a JSON object only: '
        '{"answer":"2-5 plain sentences"}. Use ONLY the numbers present in FACTS, written exactly as given (you may add units). '
        'Do not calculate new numbers, percentages or totals, and do not predict other conditions. '
        'If FACTS cannot answer the question, say so. Mention that the values come from run ' + facts['run_id'][:8] +
        ' and are simulated estimates, not a safety certification.\n'
        f'FACTS: {json.dumps(facts)}')
    return [{'role': 'system', 'content': system}, {'role': 'user', 'content': question}]


NUMBER = re.compile(r'(?<![\w.])-?\d+(?:[.,]\d+)*(?:\.\d+)?')


def _numbers(text):
    out = []
    for m in NUMBER.findall(text):
        try:
            out.append(float(m.replace(',', '')))
        except ValueError:
            pass
    return out


def _fact_numbers(value, out):
    if isinstance(value, bool) or value is None:
        return out
    if isinstance(value, (int, float)):
        out.add(round(float(value), 6))
    elif isinstance(value, dict):
        for v in value.values():
            _fact_numbers(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _fact_numbers(v, out)
    elif isinstance(value, str):
        out.update(round(n, 6) for n in _numbers(value))
    return out


def unsupported_numbers(answer, facts, question=''):
    """Numbers in the answer that are not in the facts, the question, the run id or an asset id."""
    allowed = _fact_numbers(facts, set()) | {round(n, 6) for n in _numbers(question)}
    ids = ' '.join([facts['run_id']] + facts['overloaded_assets'] + [x['id'] for x in facts['largest_overflows']] + list(facts['asset_status_counts']))
    allowed |= {round(n, 6) for n in _numbers(ids)}
    bad = []
    for n in _numbers(answer):
        if any(abs(n - a) <= max(0.051, 0.0005 * abs(a)) for a in allowed):
            continue
        bad.append(n)
    return bad


def fallback_answer(facts):
    parts = [f'Run {facts["run_id"][:8]} (a simulated estimate) has the verdict "{facts["verdict"]}".']
    if facts['overflow_point_count']:
        parts.append(f'{facts["overflow_point_count"]} node(s) overflowed, {facts["overflow_volume_m3"]} m³ in total'
                     + (f', first after {facts["first_overflow_min"]} min.' if facts['first_overflow_min'] is not None else '.'))
        top = facts['largest_overflows'][0]
        parts.append(f'The largest overflow is at {top["id"]}: {top["overflow_volume_m3"]} m³, peak depth {top["max_depth_m"]} m.')
    else:
        parts.append('No node overflowed in this run.')
    parts.append(f'Peak modelled depth is {facts["peak_depth_m"]} m. This is not a safety certification.')
    return ' '.join(parts)
