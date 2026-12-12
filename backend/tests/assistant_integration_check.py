"""AI assistant over real HTTP + PostGIS + worker, with tests/fake_llm.py as the model.
API must run with GAUGE_LLM_BASE_URL=http://127.0.0.1:8765/v1 and GAUGE_LLM_API_KEY=fake-test-key.
GAUGE_ALLOW_TEST_MUTATIONS=1 DATABASE_URL=... python tests/assistant_integration_check.py"""
import json, os, time, uuid, sys
from pathlib import Path
import httpx


def main():
    if os.getenv('GAUGE_ALLOW_TEST_MUTATIONS') != '1':
        raise SystemExit('Use an isolated test database/API and set GAUGE_ALLOW_TEST_MUTATIONS=1.')
    base = os.getenv('GAUGE_TEST_API', 'http://127.0.0.1:8000') + '/api/v1'
    fx = Path(__file__).resolve().parents[2] / 'examples'
    checks = []

    def check(name, ok):
        assert ok, name
        checks.append(name); print('PASS', name, flush=True)

    with httpx.Client(base_url=base, trust_env=False, timeout=90) as a:
        cred = {'email': f'ai-{uuid.uuid4().hex[:12]}@example.org', 'password': 'Gauge-test-only-2026'}
        a.post('/auth/register', json={'name': 'AI tester', **cred})
        a.headers['X-CSRF-Token'] = a.post('/auth/login', json=cred).json()['csrf_token']
        pid = a.post('/projects', json={'name': 'AI check'}).json()['id']
        a.put(f'/projects/{pid}/area', json={'geometry': json.loads((fx / 'study_area.geojson').read_text()), 'crs': 'EPSG:4326'})
        up = a.post(f'/projects/{pid}/uploads', files={'file': ('reference_network.geojson', (fx / 'reference_network.geojson').read_bytes(), 'application/geo+json')}).json()
        d = a.post(f'/projects/{pid}/networks/validate', json={'artifact_id': up['artifact_id'], 'source_note': 'Synthetic engineering test network; not surveyed.'}).json()
        n = a.post('/networks/' + d['id'] + '/accept', json={'acknowledge_warnings': True, 'digest': d['digest']}).json()
        check('AI reported available', a.get('/capabilities').json()['ai_available'] and a.get('/assistant/status').json()['configured'])
        sid = a.post(f'/projects/{pid}/scenarios', json={'name': 'AI scenario', 'baseline_network_id': n['id']}).json()['id']
        say = lambda text: a.post(f'/scenarios/{sid}/assistant', json={'message': text, 'history': []})
        r = say('Please enlarge p1 to 900 mm').json()
        check('Request becomes a validated proposal with preview', r['kind'] == 'proposal' and r['proposal']['params']['new_diameter_m'] == 0.9 and r['preview']['diff']['changed'][0]['id'] == 'P1')
        check('Proposal saves nothing before confirmation (BR-4)', a.get(f'/scenarios/{sid}').json()['current_revision'] == 1)
        r2 = say('enlarge p2').json()
        check('Missing parameter takes the catalogue default and is flagged', r2['kind'] == 'proposal' and r2['defaulted'] == ['new_diameter_m'])
        check('Ambiguous request becomes a question', say('make it better').json()['kind'] == 'question')
        check('Missing target becomes a question', say('add a tank').json()['kind'] == 'question')
        dec = say('add a canal from J1 to O1').json()
        check('Unsupported request declined with supported actions', dec['kind'] == 'decline' and 'enlarge pipe' in dec['message'])
        bad = say('enlarge p9 to 900 mm').json()
        check('Proposal for a missing asset rejected by the engine', bad['kind'] == 'invalid' and 'P9' in bad['message'] and bad['proposal'] is None)
        small = say('enlarge p3 to 300 mm').json()
        check('Proposal breaking an engineering rule rejected', small['kind'] == 'invalid' and 'larger' in small['message'])
        ok = a.post(f'/scenarios/{sid}/interventions', json={**r['proposal'], 'expected_revision': 1, 'origin': 'ai'})
        check('Confirmed proposal applied as a new revision', ok.status_code == 201 and ok.json()['current_revision'] == 2)
        acts = [x['action'] for x in a.get(f'/projects/{pid}/activity').json()]
        check('AI commands and confirmation audited', 'ai.command' in acts and 'ai.proposal_confirmed' in acts)
        load = a.post(f'/projects/{pid}/loads', json={'name': 'Inflow', 'network_id': n['id'], 'duration_s': 1800, 'rainfall': None,
                                                       'point_inflows': [{'target_node_id': 'J1', 'mode': 'volume', 'volume_m3': 1000, 'duration_s': 900, 'unit': 'm³'}]}).json()
        run = a.post(f'/projects/{pid}/runs', json={'network_id': n['id'], 'load_id': load['id']}).json()
        for _ in range(240):
            run = a.get('/runs/' + run['id']).json()
            if run['state'] in ['SUCCEEDED', 'FAILED']:
                break
            time.sleep(.5)
        e = a.post(f"/runs/{run['id']}/explain", json={'question': 'Why does this flood?'}).json()
        check('Explanation cites the run and uses stored values', e['source'] == 'ai' and run['id'][:8] in e['answer'] and e['run_id'] == run['id'])
        e2 = a.post(f"/runs/{run['id']}/explain", json={'question': 'invent a number please'}).json()
        check('Invented number blocked and replaced by stored values (FR-25)', e2['source'] == 'stored-values' and '63' not in e2['answer'])
    print(f'{len(checks)} assistant integration checks passed.')


if __name__ == '__main__':
    main()
