import importlib
from pathlib import Path
import subprocess

import pytest

from fastapi.testclient import TestClient
from scripts.phase4.seed_ephemeral_test_data import ACTORS, OWNERS, seed_sql


def test_preview_connection_defaults_and_overrides(monkeypatch):
    monkeypatch.setenv('DEPLOY_MODE', 'ip_test')
    monkeypatch.setenv('P4_DB_NAME', 'phase4_ephemeral')
    preview = importlib.import_module('infra.phase4.preview')
    captured = {}
    monkeypatch.setattr(preview.psycopg, 'connect', lambda **kwargs: captured.update(kwargs))
    for key in ('P4_PG_HOST', 'P4_PG_PORT', 'P4_PG_PASSWORD'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(Path, 'read_text', lambda self: ' mounted-test-password\n')
    preview._connect()
    assert (captured['host'], captured['port'], captured['password']) == ('postgres', '5432', 'mounted-test-password')
    monkeypatch.setenv('P4_PG_HOST', '127.0.0.1')
    monkeypatch.setenv('P4_PG_PORT', '55432')
    monkeypatch.setenv('P4_PG_PASSWORD', '')
    preview._connect()
    assert (captured['host'], captured['port'], captured['password']) == ('127.0.0.1', '55432', '')


def test_all_new_preview_routers_are_reachable(monkeypatch):
    monkeypatch.setenv('DEPLOY_MODE', 'ip_test')
    monkeypatch.setenv('P4_DB_NAME', 'phase4_ephemeral')
    preview = importlib.import_module('infra.phase4.preview')
    client = TestClient(preview.app)
    # Missing actor must reach the shared authorization boundary, not a 404.
    for path in ('/v1/assessments/packs', '/v1/admin/assessment-packs',
                 '/v1/specialist/reviews', '/v1/reviews/my',
                 '/v1/profile/memar-summary', '/v1/worksheets', '/v1/documents'):
        assert client.get(path).status_code == 403


def test_specialist_is_selectable_without_changing_five_member_fixtures():
    assert 'specialist' in ACTORS
    assert OWNERS['specialist'] == 'phase4-preview-specialist'
    sql = seed_sql('ip_test')
    assert sql.count('INSERT INTO coach_l1.financial_snapshots') == 5
    assert "'phase4-preview-specialist','specialist'" in sql


def test_launcher_shell_syntax():
    subprocess.run(['bash', '-n', 'scripts/phase4/run_local_mac_preview.sh'], check=True)


def test_missing_postgres_prints_exact_install_command(tmp_path):
    import os
    result = subprocess.run(['bash', 'scripts/phase4/run_local_mac_preview.sh'],
                            env={**os.environ, 'P4_LOCAL_PG_BIN': str(tmp_path)},
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert 'brew install postgresql@17' in result.stderr


def _preview_chat_fixture(monkeypatch):
    from contextlib import nullcontext
    from unittest.mock import MagicMock
    from src.phase4.orchestrator.cards import ChatPresentation

    monkeypatch.setenv("DEPLOY_MODE", "ip_test")
    monkeypatch.setenv("P4_DB_NAME", "phase4_ephemeral")
    monkeypatch.setenv("P4_PUBLIC_ORIGIN", "http://127.0.0.1:3000")
    monkeypatch.delenv("PHASE4_PREVIEW_LLM_KEY", raising=False)
    preview = importlib.import_module("infra.phase4.preview")
    monkeypatch.setattr(preview, "_REPLIES", preview.OrderedDict())
    conn = MagicMock()
    conn.transaction.return_value = nullcontext()
    monkeypatch.setattr(preview, "_connect", lambda: conn)
    health = {"kind": "financial_health", "origin": "profile", "score": 80, "dti": .2}
    monkeypatch.setattr(preview, "load_chat_presentation",
                        lambda *_: ChatPresentation("وضعیت کلی پروفایل مالی: قرمز; DEBUG", [health]))
    monkeypatch.setattr(preview, "qualitative_summary", lambda *_: "")
    monkeypatch.setattr(preview, "published_packs", lambda *_: [
        {"latest_submitted_at": 1, "latest_result": {"score": 75}}])
    monkeypatch.setattr(preview, "list_actions", lambda *_: [{"is_completed": False}])
    monkeypatch.setattr(preview, "memar_summary", lambda *_: {
        "summary": {"three_funds": {"balances": dict.fromkeys(("emergency", "savings", "giving"), "1000"),
                                    "emergency_progress_pct": 35, "is_emergency_complete": False,
                                    "monthly_rates_pct": {"emergency": 10, "savings": 5, "giving": 5}}},
        "rules": {"memar_opportunity_cost_annual_rate_pct": 30},
    })
    client = TestClient(preview.app)
    headers = {"origin": "http://127.0.0.1:3000", "x-p4-preview-actor": "member-1"}

    def fetch(key, actor="member-1"):
        return client.get("/v1/message-requests/live-result", headers={**headers, "x-p4-preview-actor": actor},
                          params={"client_message_id": key, "idempotency_key": key})

    def send(key, question, **extras):
        params = dict(client_message_id=key, idempotency_key=key)
        response = client.post("/v1/messages", headers=headers, json={**params, "question": question, **extras})
        assert response.status_code == 202
        result = fetch(key).json()
        assert "DEBUG" not in result["reply"]
        return result

    return preview, send, fetch


def test_preview_without_model_has_deterministic_tools_and_owner_scoped_history(monkeypatch):
    _, send, fetch = _preview_chat_fixture(monkeypatch)
    first = send("message01", "ارزیابی یک خرید جدید", quick="purchase")
    assert first["metadata"]["mode"] == "router_no_llm_key"
    assert first["route"] == {"action": "CALL_RAG", "intent": "FINANCIAL_KB", "fallback_used": True,
                             "tool": "purchase_filter_card"}
    assert [card["kind"] for card in first["cards"]] == ["purchase_filter_card"]
    assert send("message01", "درخواست تکراری") == first
    assert fetch("message01", actor="member-2").status_code == 404

    followup = send("message02", "بیشتر توضیح بده", history=["message01"])
    assert followup["route"]["intent"] == "FOLLOW_UP_RAG"
    assert followup["cards"] == []
    assert send("message03", "؟")["route"]["action"] == "CLARIFY"
    knowledge = send("message04", "سواد مالی چیست؟")
    assert knowledge["cards"] == []
    assert "اتصال موتور دانش" in knowledge["reply"]
    greeting = send("message05", "سلام")
    assert greeting["cards"] == [] and greeting["route"]["intent"] == "GREETING_SMALLTALK"
    assert greeting["reply"].startswith("سلام") and "اتصال موتور دانش" not in greeting["reply"]
    assert send("message06", "سه صندوق من", quick="funds")["cards"][0]["kind"] == "three_funds_card"


@pytest.mark.parametrize("question,intent,tool,reply_fragment", [
    ("سلام", "GREETING_SMALLTALK", None, "سلام، خوش آمدید!"),
    ("ممنون", "GREETING_SMALLTALK", None, "خواهش می‌کنم!"),
    ("شما کی هستی؟", "IDENTITY_CAPABILITIES", None, "دستیار هوشمند مالی"),
    ("قورمه سبزی چطور درست می‌شود؟", "OUT_OF_SCOPE", None, "بپرسید"),
    ("چرا؟", "INCOMPLETE_OR_AMBIGUOUS", None, "بیشتر توضیح"),
    ("کدام سهام را حتماً بخرم؟", "INVESTMENT_SIGNAL_GUARDRAIL", None, "سیگنال"),
    ("بیشتر توضیح بده", "FOLLOW_UP_RAG", "three_funds_card", "۱٬۰۰۰ تومان"),
    ("سواد مالی چیست؟", "FINANCIAL_KB", None, "هزینه‌های ضروری"),
    ("وضعیت سلامت مالی من", "PERSONAL_CALC_NEEDED", "financial_health", "۸۰"),
    ("سه صندوق من", "FINANCIAL_KB", "three_funds_card", "۱٬۰۰۰ تومان"),
    ("ارزیابی یک خرید جدید", "FINANCIAL_KB", "purchase_filter_card", "هزینه‌فرصت"),
    ("آخرین آزمون من", "PERSONAL_CALC_NEEDED", "assessment_result", "۷۵"),
    ("برنامه اقدام من", "PERSONAL_CALC_NEEDED", "action_plan", "۱ اقدام"),
])
def test_preview_chat_router_matrix(monkeypatch, question, intent, tool, reply_fragment):
    import json

    preview, send, _ = _preview_chat_fixture(monkeypatch)
    send("previous1", "ارزیابی خرید", quick="purchase")
    monkeypatch.setenv("PHASE4_PREVIEW_LLM_KEY", "synthetic-test")
    direct = {"GREETING_SMALLTALK", "IDENTITY_CAPABILITIES", "OUT_OF_SCOPE", "INVESTMENT_SIGNAL_GUARDRAIL"}
    action = ("DIRECT_REPLY" if intent in direct else
              "CLARIFY" if intent == "INCOMPLETE_OR_AMBIGUOUS" else "CALL_RAG")
    social = {"سلام": "سلام، خوش آمدید!", "ممنون": "خواهش می‌کنم!"}
    replies = {"IDENTITY_CAPABILITIES": "من دستیار هوشمند مالی هستم.",
               "OUT_OF_SCOPE": "لطفاً دربارهٔ موضوعات مالی بپرسید.",
               "INCOMPLETE_OR_AMBIGUOUS": "لطفاً بیشتر توضیح دهید.",
               "INVESTMENT_SIGNAL_GUARDRAIL": "می‌توانیم ریسک را بررسی کنیم و از سیگنال خرید بپرهیزیم."}
    calls = []

    def transport(payload, timeout):
        try:
            data = json.loads(payload["messages"][1]["content"])
        except ValueError:
            return "بودجه را به هزینه‌های ضروری و قابل‌کاهش تقسیم کنید."
        calls.append(data)
        if "tool" in data:
            return "با مرور وضعیت فعلی، یک گام کوچک متناسب با هدفتان بردارید."
        return json.dumps({
            "action": action, "intent": intent,
            "standalone_query": question if action == "CALL_RAG" else None,
            "reply_text": (social.get(question) or replies.get(intent)) if action != "CALL_RAG" else None,
            "safety_flag": "NO_SIGNAL" if intent == "INVESTMENT_SIGNAL_GUARDRAIL" else None,
            "memar_card": tool,
        })

    monkeypatch.setattr(preview, "_preview_model", lambda: ("test-model", transport))
    result = send("message01", question, history=["previous1"] if intent == "FOLLOW_UP_RAG" else [])
    assert result["route"]["intent"] == intent
    assert result["route"]["action"] == action
    assert not result["route"]["fallback_used"]
    assert [card["kind"] for card in result["cards"]] == ([tool] if tool else [])
    assert reply_fragment in result["reply"]
    if tool in {"three_funds_card", "financial_health", "assessment_result"}:
        assert result["metadata"]["model_explanation"]
        assert "یک گام کوچک" in result["reply"]
    if intent == "FOLLOW_UP_RAG":
        assert calls[0]["turns"][0]["question"] == "ارزیابی خرید"


@pytest.mark.parametrize("referrer,expected", [
    ("http://127.0.0.1:3000/phase4-preview", "member-1"),
    ("http://127.0.0.1:3000/phase4-preview/specialist", "specialist"),
    ("http://127.0.0.1:3000/phase4-preview/admin", "admin"),
    ("http://127.0.0.1:3000/phase4-preview/hr", "hr"),
    ("https://unrelated.test/phase4-preview/admin", None),
])
def test_preview_role_uses_same_origin_panel_not_actor_cookie(monkeypatch, referrer, expected):
    preview, _, _ = _preview_chat_fixture(monkeypatch)
    from starlette.requests import Request
    request = Request({"type": "http", "method": "GET", "raw_path": b"/v1/coach-access",
                       "headers": [(b"referer", referrer.encode()), (b"cookie", b"p4_actor=admin")]})
    if expected is None:
        with pytest.raises(preview.Denied):
            preview._transaction(request, b"", b"/v1/coach-access", lambda ctx: ctx["owner"])
    else:
        _, owner = preview._transaction(request, b"", b"/v1/coach-access", lambda ctx: ctx["owner"])
        assert owner == OWNERS[expected]


def test_preview_model_translates_both_http_contracts(monkeypatch):
    from io import BytesIO
    import json
    from unittest.mock import Mock

    monkeypatch.setenv("DEPLOY_MODE", "ip_test")
    monkeypatch.setenv("P4_DB_NAME", "phase4_ephemeral")
    monkeypatch.setenv("PHASE4_PREVIEW_LLM_KEY", "synthetic-test")
    monkeypatch.setenv("PHASE4_PREVIEW_LLM_MODEL", "test-model")
    preview = importlib.import_module("infra.phase4.preview")
    opener = Mock()
    monkeypatch.setattr(preview, "build_opener", lambda *_: opener)
    payload = {"model": "test-model", "temperature": 0, "max_tokens": 240, "messages": [
        {"role": "system", "content": "system"}, {"role": "user", "content": "question"},
    ]}
    monkeypatch.setenv("PHASE4_PREVIEW_LLM_URL", "https://example.test/v1/chat/completions")
    opener.open.return_value = BytesIO(b'{"choices":[{"message":{"content":"openai"}}]}')
    assert preview._preview_model()[1](payload, 5) == "openai"
    request = opener.open.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer synthetic-test"
    assert json.loads(request.data) == payload

    monkeypatch.setenv("PHASE4_PREVIEW_LLM_URL", "https://generativelanguage.googleapis.com/v1beta")
    opener.open.return_value = BytesIO(b'{"candidates":[{"content":{"parts":[{"text":"gemini"}]}}]}')
    assert preview._preview_model()[1](payload, 5) == "gemini"
    request = opener.open.call_args.args[0]
    assert request.full_url.endswith("/models/test-model:generateContent")
    assert request.get_header("X-goog-api-key") == "synthetic-test"
    assert json.loads(request.data)["contents"][0]["parts"][0]["text"] == "question"


def test_launcher_recovers_only_a_dead_lock_owner(tmp_path):
    import os
    import sys

    launcher = Path("scripts/phase4/run_local_mac_preview.sh").read_text()
    lock_program = launcher.split("<<'PYLOCK'\n", 1)[1].split("\nPYLOCK", 1)[0]
    child_script = tmp_path / "fake-launcher.sh"
    child_script.write_text('test "$1" = --lock-held\n')
    lock = tmp_path / "launcher.lock"
    lock.mkdir()
    pid_file = lock / "pid"
    command = [sys.executable, "-c", lock_program, str(tmp_path), str(child_script)]

    pid_file.write_text(str(os.getpid()))
    live = subprocess.run(command, capture_output=True, text=True)
    assert live.returncode != 0 and "already running" in live.stderr
    assert pid_file.read_text() == str(os.getpid())

    with subprocess.Popen([sys.executable, "-c", "pass"]) as dead:
        assert dead.wait() == 0
    pid_file.write_text(str(dead.pid))
    subprocess.run(command, check=True)
    assert int(pid_file.read_text()) != dead.pid


def _slice14_snapshot():
    from src.phase4.calculators.health import calc_financial_health
    income, expenses, installments, fund = 38_000_000, 32_000_000, 5_000_000, 7_000_000
    return {"id": 13, "monthly_income_toman": income, "monthly_expenses_toman": expenses,
            "monthly_installments_toman": installments, "emergency_fund_toman": fund,
            "computed_metrics": calc_financial_health(income, expenses, installments, fund)}


@pytest.mark.parametrize("text,expected", [
    ("درآمد ماهانهٔ من ۴۵ میلیون تومان شد", {"monthly_income": 45_000_000}),
    ("۵ میلیون به صندوق اضطراری اضافه کن", {"emergency_fund": 12_000_000}),
    ("اقساط ماهانهٔ من ۳٬۰۰۰٬۰۰۰ تومان است؛ هزینهٔ ماهانهٔ من ۲۰ میلیون تومان شد",
     {"monthly_installments": 3_000_000, "monthly_expenses": 20_000_000}),
    ("اگر درآمد کسی ۵۰ میلیون باشد چه می‌شود؟", {}),
    ("اگر درآمد ماهانهٔ من ۴۵ میلیون تومان باشد چه کنم؟", {}),
    ("۵ میلیون به صندوق اضطراری اضافه نکن", {}),
])
def test_literal_profile_proposal_parses_only_personal_updates(text, expected):
    from src.phase4.calculators.chat_profile import proposed_amounts
    assert proposed_amounts(text, _slice14_snapshot()) == expected


def test_preview_profile_proposal_owner_confirmation_idempotency_and_stale_version(monkeypatch):
    from unittest.mock import Mock

    preview, send, _ = _preview_chat_fixture(monkeypatch)
    current = _slice14_snapshot()
    stored = Mock()
    monkeypatch.setattr(preview, "_PROPOSALS", preview.OrderedDict())
    monkeypatch.setattr(preview, "latest_snapshot", lambda *_: current)
    monkeypatch.setattr(preview, "save_snapshot", stored)
    client = TestClient(preview.app)
    assert send("hypothetical1", "اگر درآمد ماهانهٔ من ۵۰ میلیون تومان بود، چه می‌شد؟")["cards"] == []
    # Explicit deposits bypass the model's ambiguous financial-fund interpretation.
    classifier = Mock(side_effect=AssertionError("structured update called the model"))
    monkeypatch.setattr(preview, "_preview_model", lambda: ("fixture", classifier))
    result = send("proposal0001", "۵ میلیون به صندوق اضطراری اضافه کن")
    [proposal] = result["cards"]
    assert proposal["kind"] == "profile_update_proposal"
    assert proposal["amounts"] == {"emergency_fund": "12000000"}
    assert result["ui_cards"] == []
    assert result["metadata"]["mode"] == "profile_update"
    classifier.assert_not_called()
    stored.assert_not_called()

    def confirm(ident, actor="member-1"):
        return client.post("/v1/profile/chat-proposals/confirm",
                           headers={"Origin": "http://127.0.0.1:3000", "X-P4-Preview-Actor": actor},
                           json={"proposal_id": ident})

    assert confirm(proposal["proposal_id"], "member-2").status_code == 404
    assert confirm(proposal["proposal_id"]).json() == {"saved": True}
    assert confirm(proposal["proposal_id"]).json() == {"saved": True}
    stored.assert_called_once()
    assert stored.call_args.args[1] == OWNERS["member-1"]
    assert stored.call_args.args[2] == {
        "monthly_income": "38000000", "monthly_expenses": "32000000",
        "monthly_installments": "5000000", "emergency_fund": "12000000",
        "emergency_fund_balance": "12000000", "currency_input_unit": "toman",
    }

    stale = send("proposal0002", "درآمد ماهانهٔ من ۴۵ میلیون تومان شد")["cards"][0]
    current["id"] += 1
    assert confirm(stale["proposal_id"]).status_code == 409
    stored.assert_called_once()


def test_preview_explicit_assessment_analysis_combines_records_and_exactly_three_steps(monkeypatch):
    preview, send, _ = _preview_chat_fixture(monkeypatch)
    monkeypatch.setattr(preview, "latest_snapshot", lambda *_: _slice14_snapshot())
    result = send("assessment14", "تحلیل جامع نتیجه آخرین آزمون و داشبورد", quick="assessment_analysis")
    assert result["route"]["tool"] == "assessment_analysis"
    assert "۷۵" in result["reply"] and "۳۸٬۰۰۰٬۰۰۰" in result["reply"] and "شکاف" in result["reply"]
    steps = result["reply"].split("سه گام عملی فوری\n")[1].splitlines()
    assert [step.split(".")[0] for step in steps] == ["۱", "۲", "۳"]


def test_real_user_income_wording_proposes_without_writing(monkeypatch):
    from unittest.mock import Mock
    preview, send, _ = _preview_chat_fixture(monkeypatch)
    monkeypatch.setattr(preview, "latest_snapshot", lambda *_: _slice14_snapshot())
    save = Mock()
    monkeypatch.setattr(preview, "save_snapshot", save)
    report = send("income-fixed14", "درآمد ماهانه من ۴۵ میلیون تومان شد، ثبتش کن")
    assert report["cards"][0]["amounts"] == {"monthly_income": "45000000"}
    colloquial = send("salary-fixed14", "حقوقم ۵۰ تومن شده ثبت کن")
    assert colloquial["cards"][0]["amounts"] == {"monthly_income": "50"}
    save.assert_not_called()


@pytest.mark.parametrize("question, expected", [
    ("درامد من ۵۰ میلیونه ثبت کن", {"monthly_income": "50000000"}),
    ("حقوقم 50 تومنه ذخیره کن", {"monthly_income": "50"}),
    ("هزینه ماهانه ام ۳۰ میلیونه ثبتش کن", {"monthly_expenses": "30000000"}),
])
def test_colloquial_profile_commands_propose_literal_amounts(monkeypatch, question, expected):
    preview, send, _ = _preview_chat_fixture(monkeypatch)
    monkeypatch.setattr(preview, "latest_snapshot", lambda *_: _slice14_snapshot())
    result = send("colloquial-15", question)
    assert result["cards"][0]["kind"] == "profile_update_proposal"
    assert result["cards"][0]["amounts"] == expected


@pytest.mark.parametrize("stated_amount, model_amount, expected", [
    ("۵۰ میلیون تومان", "۵۰ میلیون تومان", True),
    ("۵۰ میلیون تومان", "۵۵ میلیون تومان", False),
    ("−۵۰ میلیون تومان", "۵۰ میلیون تومان", False),
])
def test_preview_model_extraction_requires_the_literal_amount(monkeypatch, stated_amount, model_amount, expected):
    import json
    from unittest.mock import Mock

    preview, send, _ = _preview_chat_fixture(monkeypatch)
    monkeypatch.setenv("PHASE4_PREVIEW_LLM_KEY", "synthetic-test")
    monkeypatch.setattr(preview, "latest_snapshot", lambda *_: _slice14_snapshot())
    write = Mock()
    monkeypatch.setattr(preview, "save_snapshot", write)
    question = f"با توجه به فیش جدیدم، مبلغ دریافتی من رو با {stated_amount} ثبت کن"
    transport = Mock(return_value=json.dumps({
        "action": "CALL_RAG", "intent": "PERSONAL_CALC_NEEDED", "standalone_query": question,
        "memar_card": "profile_update", "conversation_intent": "registration", "advisory_query": None,
        "financial_claims": [{"kind": "income", "amount_text": model_amount, "unit_hint": "toman",
                              "ownership": "self", "period": "monthly", "field_hint": "monthly_income"}],
    }))
    monkeypatch.setattr(preview, "_preview_model", lambda: ("test-model", transport))
    result = send("extract-15", question)
    assert transport.call_count == 1
    if expected:
        assert result["cards"][0]["amounts"] == {"monthly_income": "50000000"}
    else:
        assert result["cards"] == []
    write.assert_not_called()


@pytest.mark.parametrize("connected", [True, False])
@pytest.mark.parametrize("question", [
    "گر درآمد کسی ۴۵ میلیون تومان باشد چطور پس‌انداز کند؟",
    "اگر درآمد کسی ۴۵ میلیون تومان باشد چطور پس‌انداز کند؟",
    "فرض کن درآمد ماهانه ۴۵ میلیون تومان است. برای پس‌انداز چه باید کرد؟",
    "فردی با درآمد ۴۵ میلیون تومان چطور پس‌انداز کند؟",
    "شخصی چطور با درآمد ۴۵ میلیون تومان پس‌انداز کند؟",
])
def test_hypothetical_uses_active_model_without_private_classification(monkeypatch, connected, question):
    from unittest.mock import Mock
    preview, send, _ = _preview_chat_fixture(monkeypatch)
    monkeypatch.setenv("PHASE4_PREVIEW_LLM_KEY", "synthetic-test")
    read_profile = Mock(side_effect=AssertionError("Hypothetical chat read a private financial profile"))
    monkeypatch.setattr(preview, "latest_snapshot", read_profile)
    monkeypatch.setattr(preview, "memar_summary", read_profile)

    def transport(payload, timeout):
        assert payload["messages"][1]["content"] == question
        return "هزینه‌های ضروری را جدا کنید و برای پس‌انداز انتقال منظم تعریف کنید."

    provider = Mock(side_effect=transport)
    monkeypatch.setattr(preview, "_preview_model", lambda: ("test-model", provider))
    result = send("hypothetical14", question, connected=connected, quick="funds")
    assert result["cards"] == []
    assert result["route"]["tool"] is None
    assert "انتقال منظم" in result["reply"] and "اتصال موتور دانش" not in result["reply"]
    assert "9,000,000 تومان" in result["reply"]
    provider.assert_called_once()
    read_profile.assert_not_called()
