"""AI assistant guards (FR-23/24/25) without a network or a real model."""
import json

import httpx
import pytest

from app import assistant as ai, catalogue

ITEMS = [dict(i, unit_cost=None) for i in catalogue.SEED_V1]


def test_parse_proposal_fills_defaults_and_keeps_only_known_fields():
    kind, msg, prop, defaulted = ai.parse_command({'kind': 'proposal', 'type_code': 'new_pipe', 'message': 'Add relief pipe',
                                                   'targets': {'from_node': 'J1', 'to_node': 'J3', 'evil': 'x'}, 'params': {'diameter_m': '0.8'}}, ITEMS)
    assert kind == 'proposal' and prop['targets'] == {'from_node': 'J1', 'to_node': 'J3'}
    assert prop['params'] == {'diameter_m': 0.8, 'roughness': 0.013} and defaulted == ['roughness']


def test_parse_missing_target_becomes_question():
    kind, msg, prop, _ = ai.parse_command({'kind': 'proposal', 'type_code': 'pipe_enlarge', 'targets': {}, 'params': {}}, ITEMS)
    assert kind == 'question' and prop is None and 'link id' in msg


def test_parse_unknown_action_and_decline_list_supported_actions():
    for reply in [{'kind': 'proposal', 'type_code': 'canal', 'targets': {}}, {'kind': 'decline', 'message': 'Canals are not supported.'}]:
        kind, msg, prop, _ = ai.parse_command(reply, ITEMS)
        assert kind == 'decline' and 'enlarge pipe' in msg and prop is None
    assert ai.parse_command('nonsense', ITEMS)[0] == 'invalid'


FACTS = {'run_id': 'abcd1234-0000', 'scenario_run': False, 'verdict': 'Overloaded', 'overflow_volume_m3': 737.5, 'overflow_point_count': 1,
         'first_overflow_min': 4.2, 'peak_depth_m': 1.8, 'asset_status_counts': {'Overloaded': 3}, 'overloaded_assets': ['J1', 'P1'],
         'largest_overflows': [{'id': 'J1', 'kind': 'junction', 'overflow_volume_m3': 737.5, 'max_depth_m': 1.8, 'overflow_duration_min': 12.0, 'first_overflow_min': 4.2}],
         'routing_continuity_error_pct': 0.1}


def test_number_guard_accepts_stored_values_and_rejects_invented_ones():
    ok = 'Run abcd1234 is Overloaded: J1 overflowed 737.5 m³ after 4.2 min, peak depth 1.80 m. 1 node overflowed.'
    assert ai.unsupported_numbers(ok, FACTS) == []
    assert ai.unsupported_numbers('Enlarging P1 would cut overflow by 40%.', FACTS) == [40.0]
    assert ai.unsupported_numbers('About 2,000 m³ overflowed.', FACTS) == [2000.0]
    assert ai.unsupported_numbers('What about 25 mm/h? The run used the stored load.', FACTS, 'what about 25 mm/h rain') == []


def test_fallback_uses_only_facts():
    text = ai.fallback_answer(FACTS)
    assert ai.unsupported_numbers(text, FACTS) == [] and 'not a safety certification' in text


def test_chat_handles_service_failures(monkeypatch):
    monkeypatch.setenv('GAUGE_LLM_API_KEY', 'test')
    def reply(status, body):
        return httpx.MockTransport(lambda request: httpx.Response(status, json=body))
    good = {'choices': [{'message': {'content': json.dumps({'kind': 'question', 'message': 'Which pipe?'})}}]}
    assert ai.chat([{'role': 'user', 'content': 'x'}], reply(200, good))['kind'] == 'question'
    for status, words in [(401, 'API key'), (429, 'rate limit'), (500, 'error')]:
        with pytest.raises(ai.AssistantUnavailable, match=words):
            ai.chat([], reply(status, {}))
    with pytest.raises(ai.AssistantUnavailable, match='unreadable'):
        ai.chat([], reply(200, {'choices': [{'message': {'content': 'not json'}}]}))
    monkeypatch.delenv('GAUGE_LLM_API_KEY')
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    with pytest.raises(ai.AssistantUnavailable, match='not configured'):
        ai.chat([])


def test_prompt_lists_only_catalogue_actions_and_assets():
    payload = {'features': [{'properties': {'id': 'P1', 'kind': 'pipe'}}, {'properties': {'id': 'J1', 'kind': 'junction'}}]}
    msgs = ai.command_messages('enlarge P1', [{'role': 'assistant', 'content': 'hi'}], ITEMS, payload, [])
    assert msgs[0]['role'] == 'system' and '"pipe": ["P1"]' in msgs[0]['content'] and 'pipe_enlarge' in msgs[0]['content']
    assert msgs[-1] == {'role': 'user', 'content': 'enlarge P1'}
