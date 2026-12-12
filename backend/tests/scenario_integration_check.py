"""Scenario slice over real HTTP + PostgreSQL/PostGIS + the separate PySWMM worker.
Run against an isolated, freshly initialized test database, never production:
GAUGE_ALLOW_TEST_MUTATIONS=1 DATABASE_URL=... python tests/scenario_integration_check.py
"""
import json, os, time, uuid, sys
from pathlib import Path
import httpx
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    if os.getenv('GAUGE_ALLOW_TEST_MUTATIONS') != '1' or not os.getenv('DATABASE_URL'):
        raise SystemExit('Use an isolated test database/API and set GAUGE_ALLOW_TEST_MUTATIONS=1 plus DATABASE_URL.')
    base = os.getenv('GAUGE_TEST_API', 'http://127.0.0.1:8000') + '/api/v1'
    fixtures = Path(__file__).resolve().parents[2] / 'examples'
    checks = []

    def check(name, condition):
        assert condition, name
        checks.append(name); print('PASS', name, flush=True)

    with httpx.Client(base_url=base, trust_env=False, timeout=60) as a, httpx.Client(base_url=base, trust_env=False, timeout=60) as b:
        cred = {'email': f'scn-{uuid.uuid4().hex[:12]}@example.org', 'password': 'Gauge-test-only-2026'}
        a.post('/auth/register', json={'name': 'Scenario tester', **cred})
        a.headers['X-CSRF-Token'] = a.post('/auth/login', json=cred).json()['csrf_token']
        pid = a.post('/projects', json={'name': 'Scenario check', 'description': 'Synthetic test inputs; not surveyed.'}).json()['id']
        a.put(f'/projects/{pid}/area', json={'geometry': json.loads((fixtures / 'study_area.geojson').read_text()), 'crs': 'EPSG:4326'})
        up = a.post(f'/projects/{pid}/uploads', files={'file': ('reference_network.geojson', (fixtures / 'reference_network.geojson').read_bytes(), 'application/geo+json')}).json()
        draft = a.post(f'/projects/{pid}/networks/validate', json={'artifact_id': up['artifact_id'], 'source_note': 'Synthetic engineering test network; not surveyed.'}).json()
        n = a.post('/networks/' + draft['id'] + '/accept', json={'acknowledge_warnings': True, 'digest': draft['digest']}).json()
        baseline_digest = n['digest']
        load = a.post(f'/projects/{pid}/loads', json={'name': 'Moderate inflow', 'network_id': n['id'], 'duration_s': 1800, 'rainfall': None,
                                                       'point_inflows': [{'target_node_id': 'J1', 'mode': 'volume', 'volume_m3': 1000, 'duration_s': 900, 'unit': 'm³'}]}).json()

        def run(rev_id=None):
            body = {'network_id': n['id'], 'load_id': load['id']} | ({'scenario_revision_id': rev_id} if rev_id else {})
            r = a.post(f'/projects/{pid}/runs', json=body); assert r.status_code == 202, r.text
            rid, deadline = r.json()['id'], time.monotonic() + 120
            while time.monotonic() < deadline:
                r = a.get('/runs/' + rid).json()
                if r['state'] in ['SUCCEEDED', 'FAILED', 'CANCELLED']:
                    break
                time.sleep(.5)
            assert r['state'] == 'SUCCEEDED', r
            return r

        base_run = run()
        check('Catalogue available to users', len(a.get('/catalogue/current').json()['items']) == 5)
        check('Scenario needs an accepted baseline', a.post(f'/projects/{pid}/scenarios', json={'name': 'Bad', 'baseline_network_id': draft['id'] + 'x'}).status_code in (404, 422))
        sc = a.post(f'/projects/{pid}/scenarios', json={'name': 'Enlarge P1', 'baseline_network_id': n['id']})
        check('Scenario created as revision 1 of the baseline', sc.status_code == 201 and sc.json()['latest']['effective_network_id'] == n['id'])
        sid = sc.json()['id']
        check('Scenario isolation between users', b.get(f'/scenarios/{sid}').status_code in (401, 404))
        enlarge = {'type_code': 'pipe_enlarge', 'targets': {'link_id': 'P1'}, 'params': {'new_diameter_m': 0.9}}
        pv = a.post(f'/scenarios/{sid}/interventions/preview', json=enlarge).json()
        check('Preview returns diff and affected components', pv['ok'] and pv['diff']['changed'][0]['to'] == 0.9 and 'J3' in pv['affected']['downstream'])
        check('Preview saves nothing', a.get(f'/scenarios/{sid}').json()['current_revision'] == 1)
        bad = a.post(f'/scenarios/{sid}/interventions/preview', json={**enlarge, 'params': {'new_diameter_m': 0.3}}).json()
        check('Preview explains an invalid change', not bad['ok'] and 'larger' in bad['errors'][0])
        applied = a.post(f'/scenarios/{sid}/interventions', json={**enlarge, 'expected_revision': 1})
        check('Apply creates revision 2', applied.status_code == 201 and applied.json()['current_revision'] == 2)
        rev2 = applied.json()['latest']
        check('Stale revision rejected', a.post(f'/scenarios/{sid}/interventions', json={**enlarge, 'expected_revision': 1}).status_code == 409)
        check('Invalid apply rejected with reason', a.post(f'/scenarios/{sid}/interventions', json={**enlarge, 'params': {'new_diameter_m': 9}, 'expected_revision': 2}).status_code == 422)
        eff = a.get('/networks/' + rev2['effective_network_id']).json()
        p1 = next(f['properties'] for f in eff['geojson']['features'] if f['properties']['id'] == 'P1')
        check('Effective network carries the change and label', eff['status'] == 'SCENARIO' and p1['diameter_m'] == 0.9 and p1['scenario_change']['type_code'] == 'pipe_enlarge')
        check('Baseline network unchanged (BR-1)', a.get('/networks/' + n['id']).json()['digest'] == baseline_digest)
        check('Scenario networks hidden from baseline list', all(x['status'] != 'SCENARIO' for x in a.get(f'/projects/{pid}/networks').json()))
        check('Affected components route', 'P3' in a.get(f"/scenario-revisions/{rev2['id']}/affected/0").json()['downstream'])
        scen_run = run(rev2['id'])
        check('Scenario run uses its effective network and baseline load', scen_run['network_id'] == rev2['effective_network_id'] and scen_run['baseline_network_id'] == n['id'] and scen_run['scenario_revision_id'] == rev2['id'])
        check('Enlarged pipe lowers overflow in a real SWMM run', scen_run['summary']['overflow_volume_m3'] < base_run['summary']['overflow_volume_m3'])
        tank = a.post(f'/scenarios/{sid}/interventions', json={'type_code': 'storage_tank', 'targets': {'node_id': 'J2'}, 'params': {'area_m2': 500, 'depth_m': 2}, 'expected_revision': 2}).json()
        check('Second intervention builds on the first', tank['current_revision'] == 3 and len(tank['latest']['interventions']) == 2)
        removed = a.delete(f'/scenarios/{sid}/interventions/0', params={'expected_revision': 3}).json()
        check('Removing an intervention creates a new revision', removed['current_revision'] == 4 and [i['type_code'] for i in removed['latest']['interventions']] == ['storage_tank'])
        check('Revision history retained', [r['revision'] for r in a.get(f'/scenarios/{sid}').json()['revisions']] == [1, 2, 3, 4])
        check('Scenario list shows runs', a.get(f'/projects/{pid}/scenarios').json()[0]['runs'][0]['id'] == scen_run['id'])
        blocked = a.post(f'/projects/{pid}/scenarios', json={'name': 'Blocked P1', 'baseline_network_id': n['id']}).json()
        blocked = a.post(f"/scenarios/{blocked['id']}/interventions", json={'type_code': 'partial_blockage', 'targets': {'link_id': 'P1'}, 'params': {'blocked_fraction': 0.8}, 'expected_revision': 1}).json()
        blocked_run = run(blocked['latest']['id'])
        cmp = a.post(f'/projects/{pid}/comparisons', json={'baseline_run_id': base_run['id'], 'scenario_run_ids': [scen_run['id'], blocked_run['id']]})
        check('Comparison created for compatible runs', cmp.status_code == 201)
        result = cmp.json()['result']
        check('Enlargement shown better and blockage worse at J1',
              next(r for r in result['scenarios'][0]['assets'] if r['id'] == 'J1')['outcome'] == 'better'
              and next(r for r in result['scenarios'][1]['assets'] if r['id'] == 'J1')['outcome'] == 'worse')
        check('Missing cost reported as unavailable, not zero', result['scenarios'][0]['cost']['available'] is False and result['scenarios'][0]['cost']['total'] is None)
        other_load = a.post(f'/projects/{pid}/loads', json={'name': 'Other inflow', 'network_id': n['id'], 'duration_s': 1800, 'rainfall': None,
                                                             'point_inflows': [{'target_node_id': 'J1', 'mode': 'volume', 'volume_m3': 500, 'duration_s': 900, 'unit': 'm³'}]}).json()
        r = a.post(f'/projects/{pid}/runs', json={'network_id': n['id'], 'load_id': other_load['id'], 'scenario_revision_id': rev2['id']}).json()
        for _ in range(240):
            r = a.get('/runs/' + r['id']).json()
            if r['state'] in ['SUCCEEDED', 'FAILED']:
                break
            time.sleep(.5)
        refused = a.post(f'/projects/{pid}/comparisons', json={'baseline_run_id': base_run['id'], 'scenario_run_ids': [r['id']]})
        check('Different load refused with reason (BR-7)', refused.status_code == 409 and any('different load' in x for x in refused.json()['detail']['reasons']))
        check('Scenario run cannot be the reference', a.post(f'/projects/{pid}/comparisons', json={'baseline_run_id': scen_run['id'], 'scenario_run_ids': [blocked_run['id']]}).status_code == 409)
        cid = cmp.json()['id']
        check('Comparison saved and listed', a.get(f'/projects/{pid}/comparisons').json()[0]['id'] == cid and a.get(f'/comparisons/{cid}').status_code == 200)
        check('Comparison isolation between users', b.get(f'/comparisons/{cid}').status_code in (401, 404))
        report = a.get(f'/comparisons/{cid}/report')
        check('Comparison PDF export', report.status_code == 200 and report.content.startswith(b'%PDF'))
        check('Scenario soft delete', a.delete(f'/scenarios/{sid}').status_code == 204 and a.get(f'/scenarios/{sid}').status_code == 404)
    print(f'{len(checks)} scenario integration checks passed.')


if __name__ == '__main__':
    main()
