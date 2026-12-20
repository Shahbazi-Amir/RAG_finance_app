"""G1 memory contracts through real PostgreSQL and the authenticated API."""
from dataclasses import asdict
import json
from unittest.mock import Mock
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest

from apps.api.standalone import connection
from src.phase3.rag_runtime.arvan_live_dispatch import ArvanLiveDispatch
from src.phase4.assessments.context import load_chat_presentation
from src.phase4.assessments.personalization import preferences, save_preferences
from src.phase4.orchestrator.cleo import coach_turn_with_receipt
from src.phase4.orchestrator.router import Orchestrator
from src.phase4.orchestrator.understanding import DeterministicTurnUnderstandingProvider
from src.phase4.profile.memory import get_memory
from test_assessments_and_context import CommittedDispatchPermit
from test_slice_e2_rls_and_contracts import standalone_client, postgres  # noqa: F401


QUESTION = 'برنامه‌نویس فریلنسرم، اجاره‌نشینم، دو تا بچه دارم و می‌خوام تا ۲ سال دیگه خونه بخرم'
PATH = '/v1/profile/memory'


def test_single_call_and_cross_conversation_memory(standalone_client):
    client, headers, admin = standalone_client
    a, b = headers('memory-a'), headers('memory-b')
    assert client.get(PATH, headers=a).status_code == 200
    assert client.get(PATH, headers=b).json()['revision'] == 0
    owner = admin.execute("SELECT owner_id FROM auth_l1.identity_links WHERE subject='memory-a'").fetchone()[0]
    facts = DeterministicTurnUnderstandingProvider().route(QUESTION).qualitative_facts
    transport = Mock(return_value=json.dumps({'action': 'CALL_RAG', 'intent': 'FINANCIAL_KB',
        'standalone_query': 'ثبت اطلاعات مالی', 'financial_claims': [], 'conversation_intent': 'registration',
        'advisory_query': None, 'qualitative_facts': [asdict(fact) for fact in facts]}))
    decision = Orchestrator(model='fixture', transport=transport, rewrite_follow_up=lambda q, _: q).route(QUESTION)
    transport.assert_called_once()
    with connection('DB_APP_DSN', 'history_app') as db, db.transaction():
        db.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        assert preferences(db, owner) == {'answer_style': 'standard', 'profile_enabled': True, 'documents_enabled': False}
        result = coach_turn_with_receipt(db, owner, {'question': QUESTION, 'idempotency_key': 'memory-turn-one', 'conversation_id': None},
                                        understanding=decision, defer_advisory=False)
        assert set(result['memory_updates']) == {'occupation', 'income_stability', 'housing_status', 'dependents_count', 'goals_json'}
    with connection('DB_APP_DSN', 'history_app') as db, db.transaction():
        db.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        memory = get_memory(db, owner)
        assert memory['dependents_count'] == 2 and memory['housing_status'] == 'renter'
        assert memory['goals_json'][0]['horizon'] == 'long'
        from src.phase3.storage.postgres.repository import send_t1, uid
        receipt = send_t1(db, owner, {'kind': 'send_message_request', 'contract_version': 'product.v1',
            'requested_conversation_id': None, 'client_message_id': 'memory-chat-two',
            'idempotency_key': 'memory-chat-two', 'question': 'چطور بودجه بندی کنم؟'}, uid(), uid())
        assert receipt['resolved_conversation_id'] != result['history']['conversation_id']
        summary = load_chat_presentation(db, owner, None, question='چطور بودجه بندی کنم؟').summary
        assert 'برنامه نویس' in summary and 'renter' in summary
        # The real database summary reaches generation only, never retrieval or public cache.
        query = 'چطور بودجه بندی کنم؟'
        router = Mock()
        from src.phase4.orchestrator.schemas import OrchestratorDecision
        router.route.return_value = OrchestratorDecision('CALL_RAG', 'FINANCIAL_KB', standalone_query=query)
        generate = Mock(return_value={'outcome': 'NO_ANSWER', 'claims': [], 'issues': []})
        dispatch = ArvanLiveDispatch(Path('unused.sock'), generate, orchestrator=router)
        dispatch.cache = Mock(version='fixture')
        dispatch._exchange = Mock(side_effect=lambda payload, _timeout: {
            'attempt_id': payload['attempt_id'], 'source': {'question': payload['question']}})
        permit = Mock(spec=CommittedDispatchPermit)
        permit.binding = SimpleNamespace(engine_request_id='memory-attempt', product_request_id='request', trace_id='trace')
        permit.owner_id = owner
        binding = SimpleNamespace(attempt_id='memory-attempt', attempt_request_id='request',
            attempt_trace_id='trace', owner_user_id=owner, resolved_conversation_id=receipt['resolved_conversation_id'],
            digest=lambda: 'memory-attempt')
        completed = Event()
        slot = (owner, receipt['resolved_conversation_id'])
        try:
            assert dispatch.reserve_slot(slot)
            dispatch.enqueue(permit, binding, query, receipt['message_id'], slot=slot,
                             on_complete=lambda *_: completed.set(), context_loader=lambda _: summary)
            assert completed.wait(3)
            assert dispatch._exchange.call_args.args[0]['question'] == query
            assert summary in generate.call_args.args[2][0]['answer']
            dispatch.cache.lookup.assert_not_called()
            dispatch.cache.save.assert_not_called()
        finally:
            dispatch.close()
        assert not load_chat_presentation(db, owner, None, question='فرض کن کسی مستاجر باشد').summary
        for i, question in enumerate(('فرض کن من کارمندم', 'دوستم کارمند است و دو تا بچه دارد')):
            coach_turn_with_receipt(db, owner, {'question': question, 'idempotency_key': f'memory-other-{i}'}, defer_advisory=False)
        assert get_memory(db, owner) == memory
        save_preferences(db, owner, {'answer_style': 'standard', 'profile_enabled': False, 'documents_enabled': False})
        assert not load_chat_presentation(db, owner, None).summary
        coach_turn_with_receipt(db, owner, {'question': 'کارمندم', 'idempotency_key': 'memory-optout'}, defer_advisory=False)
        assert get_memory(db, owner) == memory
    assert client.get(PATH, headers=b).json()['revision'] == 0
    assert admin.execute("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='coach_l1.qualitative_profiles'::regclass").fetchone() == (True, True)


def test_memory_merge_delete_and_consultation(standalone_client):
    client, headers, admin = standalone_client
    a, b = headers('package-a'), headers('package-b')
    first = client.put(PATH, headers=a, json={'occupation': 'teacher', 'goals_json': [{'title': 'home', 'horizon': 'long'}]})
    assert first.status_code == 200, first.text
    second = client.put(PATH, headers=a, json={'housing_status': 'renter', 'goals_json': [{'title': 'reserve', 'horizon': 'short'}]})
    assert second.status_code == 200, second.text
    assert second.json()['occupation'] == 'teacher'
    assert len(second.json()['goals_json']) == 2
    goal = first.json()['goals_json'][0]['id']
    assert client.delete(PATH + '/goal-' + goal, headers=b).status_code == 404
    assert client.get(PATH, headers=b).json()['revision'] == 0
    assert client.put(PATH, headers=a, json={'primary_concern': 'email user@example.com'}).status_code == 422
    profile = dict(monthly_income=20, monthly_expenses=10, monthly_installments=4,
                   emergency_fund=42, currency_input_unit='toman')
    assert client.post('/v1/profile', headers=a, json=profile).status_code == 201
    case = client.post('/v1/reviews/consultation', headers=a, json={'key': str(uuid4()), 'question': 'budget', 'concern': 'debt'})
    assert case.status_code in (200, 201), case.text
    package = '/v1/reviews/' + case.json()['case_code'] + '/package'
    response = client.get(package, headers=a)
    assert response.status_code == 200, response.text
    assert 'teacher' in response.text and 'provenance_json' not in response.text
    assert client.get(package, headers=b).status_code in (403, 404)
    assert client.delete(PATH + '/goal-' + goal, headers=a).status_code == 200
    assert len(client.get(PATH, headers=a).json()['goals_json']) == 1
    owner = admin.execute("SELECT owner_id FROM auth_l1.identity_links WHERE subject='package-b'").fetchone()[0]
    with connection('DB_APP_DSN', 'history_app') as db, db.transaction():
        db.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
        assert db.execute('SELECT * FROM coach_l1.qualitative_profiles').fetchall() == []
        assert db.execute("UPDATE coach_l1.qualitative_profiles SET occupation='wrong'").rowcount == 0
        assert db.execute('DELETE FROM coach_l1.qualitative_profiles').rowcount == 0


@pytest.mark.parametrize('question', [
    'فرض کن من کارمندم', 'مثلاً من فریلنسرم', 'دوستم گفت، من کارمندم',
    'برادرم کارمند است', 'من می خواهم بدانم بودجه بندی چیست',
])
def test_nonliteral_facts_are_not_accepted(question):
    transport = Mock(return_value=json.dumps({'action': 'CALL_RAG', 'intent': 'FINANCIAL_KB',
        'standalone_query': 'بودجه بندی', 'financial_claims': [], 'conversation_intent': 'advisory',
        'advisory_query': None, 'qualitative_facts': [
            {'field': 'income_stability', 'value': 'employee', 'ownership': 'self'}]}))
    decision = Orchestrator(model='fixture', transport=transport, rewrite_follow_up=lambda q, _: q).route(question)
    assert not decision.qualitative_facts
    transport.assert_called_once()
