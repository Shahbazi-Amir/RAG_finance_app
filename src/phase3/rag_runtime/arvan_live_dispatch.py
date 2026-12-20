"""Single-process, bounded staging dispatch with durable owner-scoped answers."""
from contextvars import copy_context
from src.phase4.billing.service import PlanQuotaExceeded
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
import hashlib
import json
import logging
import os
import re
from pathlib import Path
import socket
import sqlite3
import stat
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock, Timer
from time import monotonic

from src.phase3.rag_runtime.answer_presentation import (
    ANSWER_SYSTEM_PROMPT, MAX_ANSWER_CLAIMS, MAX_ANSWER_MARKDOWN, has_main_answer, split_answer_artifacts,
)
from src.phase3.rag_runtime.dispatch_claim_bridge import (
    CommittedDispatchPermit, DispatchClaimDenied,
)

from src.phase3.rag_runtime.attempt_telemetry import (
    AttemptTelemetry, REASONING_REVIEW_REASONS, REVIEW_REASONS, generation_failure,
)
from src.phase3.rag_runtime.provider_generation import (
    ARVAN_ANSWER_MODEL, COMPLETION_TOKEN_LIMIT, NON_REASONING_REVIEW, USAGE_REVIEW_REASONS,
    answer_profile, generate_with_bounded_retry,
    overlay_answer_recovery, overlay_provider_usage, provider_request_context, provider_usage_issue,
)
from src.phase3.rag_runtime.result_contract_gate import (
    has_reasoning_markup, staging_display_text,
)
from src.phase3.rag_runtime.arvan_turn_policy import ResponseCache, normalized_query, private_database
from src.phase3.rag_runtime.product_manifesto import (
    GREETING_REPLY, IDENTITY_REPLY, LIMITS_REPLY, MISSION, OUT_OF_SCOPE_REPLY, SOURCES_REPLY,
)
from src.phase4.enrichment.live_retrieval import citation_metadata, configured_retrieval, generation_context
from src.phase4.orchestrator.hybrid_cache import (
    GatewayPersonalizationAdapter, HybridCachePersonalizer, KnowledgeTurn, PrivateContext,
)
from src.phase4.orchestrator.answer_policy import apply_answer_link_policy, grounded_answer_prompt
from src.phase4.assessments.personalization import style_instruction
from src.phase4.orchestrator.router import is_hypothetical
from src.phase4.orchestrator.retrieval_plan import (
    GENERATION_RESERVE_SECONDS, VARIANT_RETRIEVAL_TIMEOUT_SECONDS,
    compose_parts, evidence_missing, search_variants,
)
from src.phase4.orchestrator.retrieval_quality import (
    POLICY_VERSION, SEMANTIC_VERSION, ReviewRequest, generate_with_relevance, semantic_key,
)

PROVIDER_RESPONSE_ISSUES = ("ROLE_OR_FINISH_REVIEW", "USAGE_OR_OUTPUT_CAP_REVIEW")
CITATION_REPAIR_GUIDANCE = (
    "\nدر اصلاح هم فقط <<<ANSWER>>> و <<<SOURCES>>> با نشانگر پایان هر بخش را بده. "
    "ابتدا برای هر نکتهٔ مستقل، شاهد پیوستهٔ آن را عیناً از قطعه‌های بازیابی‌شده انتخاب کن. "
    "تمام نکته‌ها، فهرست‌ها و گام‌های شماره‌دارِ دارای شاهد را با لحن مشاور حرفه‌ای و ترتیب منطقی نگه دار و پاسخ را به نخستین نقل‌قول یا یک مقدمهٔ کوتاه محدود نکن. "
    "از زبان عامیانه و سؤال‌های کلیشه‌ای پایان مانند «کدام نکته را بیشتر توضیح دهم؟» پرهیز کن. "
    "در مقایسه، جدول کیفی و نکتهٔ مستند را نگه دار. نمودار اختیاری و اعداد بی‌شاهد را حذف کن. "
    "در درخواست مثال، از نمونهٔ موجود در قطعه استفاده کن یا کمبود شاهد برای مثال را روشن بگو. "
    "جمله، عدد یا نقل‌قول از تاریخچه نساز. اگر شواهد هیچ ادعایی را پشتیبانی نمی‌کنند، NO_ANSWER را در ANSWER بگذار و SOURCES را خالی بگذار. "
    "جداکننده‌ها را عیناً بنویس و خط‌های SOURCES را به شکل شناسهٔ قطعه | نقل‌قول بفرست."
)
SCOPE_ROUTER_TIMEOUT_SECONDS = 5
SCOPE_ROUTER_SYSTEM_PROMPT = (
    "تو فقط یک مسیریاب فوق‌سریع برای دستیار سواد مالی فارسی هستی. "
    "بر اساس پرسش کاربر فقط یکی از این ۴ برچسب را در قالب JSON دقیق برگردان: "
    '{"route":"FINANCIAL"} یا {"route":"OUT_OF_SCOPE"} یا {"route":"GREETING"} یا {"route":"IDENTITY"}. '
    "قواعد: "
    "1) FINANCIAL: هر پرسش مرتبط با سواد مالی، پول، بودجه، پس‌انداز، بدهی، وام، بانک، سرمایه‌گذاری، "
    "بورس، بیمه، مالیات، تورم، اقتصاد فردی، معیشت، امرار معاش، کسب درآمد یا شغل، "
    "حتی در پیامی که با سلام یا تشکر آغاز می‌شود. "
    "در صورت تردید همیشه FINANCIAL برگردان. "
    "2) GREETING: کل پیام صرفاً سلام، احوالپرسی یا تشکر است و هیچ درخواست دیگری ندارد. "
    "3) IDENTITY: صرفاً پرسش دربارهٔ هویت یا مدل هوش مصنوعی دستیار بدون سؤال مالی. "
    "4) OUT_OF_SCOPE: صرفاً موضوعات کاملاً غیرمالی (سیاست، رییس‌جمهور، ورزش، فوتبال، آشپزی، فیلم، هواشناسی، "
    "تاریخ، اطلاعات عمومی و مانند آن) بدون هیچ جنبهٔ مالی یا درآمدی. "
    "هیچ توضیح اضافه‌ای ننویس؛ فقط همان شیء JSON."
)

MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_RESULTS = 128
TTL_SECONDS = 900
LIVE_ATTEMPT_TIMEOUT_SECONDS = 150
LIVE_EVIDENCE_REVIEW_SECONDS = 56
QUEUE_WAIT_SECONDS = 128
WORKER_RESPONSE_TIMEOUT_SECONDS = 55
BUSY_RETRY_SECONDS = 5


def is_follow_up(question):
    words = " ".join(re.sub(r"[^\w\s]", " ", normalized_query(question)).split())
    return bool(re.search(
        r"\b(?:همون|همان|همین|این مورد|اون مورد|این یعنی|آن یعنی)\b|"
        r"^(?:(?:خب|حالا|لطفا) )?(?:بیشتر توضیح|ادامه|مثال بزن|چرا$|چطور$|یعنی چی$|"
        r"در موردش|درباره اش|توضیح بیشتری)|^(?:یک )?مثال (?:عملی )?بزن$",
        words,
    ))


def rewrite_follow_up(question, turns):
    """Anchor a dependent request to the latest explicit topic in owner history."""
    for turn in reversed(turns):
        topic = turn["question"].strip()
        if topic and not is_follow_up(topic):
            return f"{topic[:350]} — {question[:140]}"
    if turns and turns[-1]["answer"].strip():
        return f'{turns[-1]["answer"].strip()[:350]} — {question[:140]}'
    raise DispatchClaimDenied()


def _log_unusable(reason, stage, binding=None):
    event = {"code": "UNUSABLE_RESPONSE", "reason": reason, "stage": stage}
    if binding is not None:
        event.update(request_id=binding.attempt_request_id, trace_id=binding.attempt_trace_id)
    logging.getLogger(__name__).warning("ARVAN_ANSWER_REVIEW %s", json.dumps(event))


def user_live_result(result):
    if result["state"] == "REVIEW_REQUIRED":
        return public_terminal_result("LIVE_REVIEW_REQUIRED")
    # History may contain projections saved under an older marker policy.
    if result["outcome"] == "ANSWER" and (
        has_reasoning_markup(result.get("answer_markdown")) or any(
            has_reasoning_markup(value)
            for claim in result["claims"] for value in (claim["text"], claim["quote"])
        )
    ):
        return public_terminal_result("LIVE_EXECUTION_ERROR")
    if result["outcome"] == "ANSWER" and isinstance(result.get("answer_markdown"), str):
        markdown, _ = split_answer_artifacts(result["answer_markdown"], {c["chunk_id"] for c in result["claims"]})
        if not has_main_answer(markdown):
            _log_unusable("ANSWER_BODY_MISSING_AFTER_PROJECTION", "history_projection")
            return public_terminal_result("LIVE_REVIEW_REQUIRED")
        return {**result, "answer_markdown": markdown}
    return result


def clarification_result():
    return {"state": "READY", "outcome": "CLARIFICATION", "claims": [],
            "reply": "لطفاً بگویید دربارهٔ کدام موضوع یا پرسش می‌خواهید بیشتر بدانید."}


_NON_FINANCIAL_TOPICS = (
    r"(?:فوتبال|والیبال|بسکتبال|تنیس|ورزش|آشپزی|فیلم|سینما|موسیقی)"
)
_EXPLICIT_SCOPE_TOPICS = re.compile(
    rf"\b(?:{_NON_FINANCIAL_TOPICS}|سیاست|تاریخ|پایتخت|هواشناسی|آب و هوا|رییس جمهور|رئیس جمهور)\b"
)
_TOPIC_REQUEST = re.compile(
    rf"(?:درباره ?ی?|در مورد|راجع به) {_NON_FINANCIAL_TOPICS} "
    r"(?:(?:برای(?:م| من)? |به من )?(?:حرف بزن|توضیح بده|بگو)|چی می دانی)"
)
_GREETING = r"(?:سلام|درود|وقت بخیر|صبح بخیر|عصر بخیر|شب بخیر)"
_SMALLTALK = r"(?:چطوری|چه طوری|چه طروی|حالت چطوره|حال شما چطوره|خوبی|خوب هستی|حال شما خوبه)"
_THANKS = r"(?:مرسی|ممنونم?|متشکرم|سپاس(?:گزارم)?|خیلی ممنون|دستت درد نکنه)"
_SOCIAL = rf"(?:{_GREETING}|{_SMALLTALK}|{_THANKS})"


_INCOMPLETE_REPLY = "برای پرسش‌های سواد مالی اینجا هستم. لطفاً پرسش مالی خود را کامل‌تر بنویسید. مثلاً بپرسید چگونه برای هزینه‌های ماهانه بودجه تنظیم کنید."
_CHITCHAT_REPLY = "ممنون که پرسیدید! من دستیار هوشمند سواد مالی‌ام. اگر پرسش مالی دارید، در خدمتم."


def conversational_reply(question):
    """Handle recognized non-RAG intents while preserving complete financial questions."""
    clean = re.sub(r"[^\w\s]", " ", normalized_query(question))
    words = " ".join(clean.split())
    if len(words) > 160:
        return None
    subject = re.sub(rf"^(?:{_SOCIAL} )+", "", words)
    identity = (r"(?:(?:تو |شما )?(?:کی هستی|کی هستید|کیستی|چه (?:مدل|نوع) "
                r"هوش مصنوعی هستی|چه مدلی هستی)|اسمت چیه|اسم شما چیست|مدلت چیه|مدل هوش مصنوعی ات چیست)")
    financial_identity = (
        r"(?:آیا )?(?:(?:تو|شما) )?(?:(?:یک|یه) )?"
        r"(?:مشاور مالی|(?:دستیار|مشاور)(?: هوشمند)? سواد مالی|دستیار مالی) "
        r"(?:هستی|هستید|استی)"
    )
    assistant_help = (
        r"(?:(?:این|شما) )?دستیار(?: هوشمند)? سواد مالی "
        r"(?:چیست|چیه|کیست|چه کمکی می کند|چه کاری انجام می دهد)"
        r"(?: و (?:چه کمکی می کند|چطور کمک می کند))?"
    )
    if re.fullmatch(rf"{identity}|{financial_identity}|{assistant_help}", subject):
        return IDENTITY_REPLY
    for pattern, reply in (
        (r"هدفت (?:چیه|چیست|چیه دقیقا)|(?:هدف|مأموریت|ماموریت) (?:تو|شما) چیست", MISSION),
        (r"منابعت (?:چیه|چیست|کجاست)|از چه منابعی استفاده می کنی|منابع (?:تو|شما) (?:چیه|چیست)", SOURCES_REPLY),
        (r"(?:یعنی )?(?:کل )?دانش (?:تو|شما) همین قدره|همین قدر بلدی", LIMITS_REPLY),
        (r"(?:چطور|چگونه) می (?:تونی|توانی|تونید|توانید) (?:بهم|به من) کمک کنی(?:د)?", IDENTITY_REPLY),
    ):
        if re.fullmatch(pattern, subject):
            return reply
    if re.fullmatch(rf"{_SMALLTALK}", re.sub(rf"^(?:{_GREETING} )+", "", words)):
        return "سلام! " + _CHITCHAT_REPLY if re.match(rf"{_GREETING} ", words) else _CHITCHAT_REPLY
    if not is_follow_up(question) and (
            len(subject.split()) <= 1 and not re.fullmatch(_SOCIAL, words)
            or re.fullmatch(r"(?:می شه|می شود|میشه|امکان داره|لطفا|لطفاً|من می خوام|یه سوال|یک سوال|برای اینکه)(?: (?:که|یه|یک))?", subject)):
        return _INCOMPLETE_REPLY
    if _has_financial_cue(question):
        return None
    if re.fullmatch(r"(?:رییس|رئیس) جمهور ایران (?:کیه|کیست|چه کسی است)", subject):
        return OUT_OF_SCOPE_REPLY
    if _TOPIC_REQUEST.fullmatch(subject) or re.fullmatch(
        rf"{_NON_FINANCIAL_TOPICS} (?:چیست|چیه|یعنی چی)", subject,
    ) or re.fullmatch(
        r"(?:پایتخت [^ ]+ (?:کجاست|کجاستش|چیست|کجاست دقیقا)|طرز تهیه (?:کیک|پیتزا|املت)(?: خانگی)?|چطور (?:کیک|پیتزا|املت) (?:بپزم|درست کنم)|"
        r"(?:هوای|آب و هوای) (?:امروز|فردا)(?: تهران)? (?:چطوره|چطور است)|"
        r"نتیجه (?:بازی|مسابقه) (?:فوتبال|والیبال) (?:چی شد|چه شد))", subject,
    ):
        return OUT_OF_SCOPE_REPLY
    intro = (rf"(?:{identity}|خودت رو معرفی کن|چه کمکی می تونی بکنی|"
             r"چه کمکی می توانی بکنی|چه کمکی می کنی|چه کاری می تونی انجام بدی)")
    help_request = (
        r"(?:(?:تو |شما )?چه نوع هوش مصنوعی هستی و در چه زمینه هایی می تونی کمک کنی|"
        r"چه نوع سوالی بپرسم که جواب بدی|(?:دیگه )?در چه حوزه هایی می تونم سوال بپرسم)"
    )
    if re.fullmatch(rf"(?:{intro})(?: {intro})*|{help_request}", subject):
        return IDENTITY_REPLY
    if not re.fullmatch(rf"{_SOCIAL}(?: {_SOCIAL})*", words):
        return None
    if re.fullmatch(_THANKS, words):
        return "خواهش می‌کنم! اگر پرسش دیگری دربارهٔ سواد مالی داری، خوشحال می‌شوم کمک کنم."
    return GREETING_REPLY


def _parse_scope_route(raw_content):
    if not isinstance(raw_content, str):
        return "FINANCIAL"
    def unique(items):
        if len(items) != 1 or items[0][0] != "route":
            raise ValueError("invalid scope response")
        return dict(items)
    try:
        parsed = json.loads(raw_content, object_pairs_hook=unique)
    except ValueError:
        return "FINANCIAL"
    route = parsed.get("route") if isinstance(parsed, dict) else None
    return route if isinstance(route, str) and route in {
        "FINANCIAL", "OUT_OF_SCOPE", "GREETING", "IDENTITY",
    } else "FINANCIAL"


_FINANCIAL_CUES = re.compile(
    r"مالی|پول|بودجه|پس[\s‌-]*انداز|بدهی|وام|بانک|سرمایه|بورس|بیمه|مالیات|تورم|"
    r"اقتصاد|در[اآ]مد|شغل|حقوق|دستمزد|قیمت|هزینه|خرج|مخارج|دارایی|اعتبار|پرداخت|سود|خرید|فروش|قسط|"
    r"معیشت|معاش|ت[أا]مین[\s‌]+زندگی|"
    r"کار[\s‌]+(?:دوم|پاره[\s‌-]*وقت)|اشتغال|استخدام|کسب[\s‌-]*و[\s‌-]*کار"
)


def _has_financial_cue(question):
    return bool(_FINANCIAL_CUES.search(normalized_query(question)))


def _pinned_gateway_settings(diagnostic_root, gateway_settings):
    from urllib import parse

    receipt_sha = "7c4d5a8867ef4ac62cbf7171185d92e74f1be6f6214a35abbcf04be0de77b37e"
    receipt = None
    for path in diagnostic_root.glob("C028_one_diagnostic_*/C028.summary.*.json"):
        if path.is_file():
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() == receipt_sha:
                receipt = json.loads(raw)
                break
    values = {}
    for line in gateway_settings.read_text(encoding="utf-8-sig").splitlines():
        m = re.fullmatch(r"\s*(?:export\s+)?(ARVAN_GATEWAY_URL|ARVAN_GATEWAY_API_KEY)\s*=\s*(.*)", line)
        if m:
            key, val = m.groups()
            if key in values:
                raise ValueError("GATEWAY_SETTINGS_DUPLICATE")
            val = val.strip()
            if val.startswith(("'", '"')):
                if len(val) < 2 or val[-1] != val[0]:
                    raise ValueError("GATEWAY_SETTINGS_INVALID")
                val = val[1:-1]
            else:
                val = val.split(" #", 1)[0].strip()
            values[key] = val
    parts = parse.urlsplit(values.get("ARVAN_GATEWAY_URL", ""))
    secret = values.get("ARVAN_GATEWAY_API_KEY", "")
    endpoint = parse.urlunsplit(("https", parts.netloc, "/v1/chat/completions", "", ""))
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.port is not None or parts.query or parts.fragment
            or parts.path.rstrip("/") not in ("", "/v1", "/v1/chat/completions")
            or not secret or "*" in secret or secret.startswith("<") or any(c.isspace() for c in secret)
            or not receipt or receipt.get("http_status") != 200
            or hashlib.sha256(endpoint.encode()).hexdigest() != receipt["identity"]["endpoint_fingerprint_sha256"]):
        raise ValueError("GATEWAY_SETTINGS_INVALID")

    return endpoint, secret


def build_scope_router(diagnostic_root, gateway_settings):
    """Build a bounded, fail-safe pre-RAG scope classifier on the pinned HTTPS gateway."""
    from urllib import request

    endpoint, secret = _pinned_gateway_settings(diagnostic_root, gateway_settings)

    class NoRedirect(request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    opener = request.build_opener(request.ProxyHandler({}), NoRedirect())
    profile = {"model": ARVAN_ANSWER_MODEL, "temperature": 0, "max_tokens": 48}

    def classify(question, turns=()):
        if turns or len(question) > 400 or _has_financial_cue(question):
            return "FINANCIAL"
        messages = [
            {"role": "system", "content": SCOPE_ROUTER_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(
                {"question": question},
                ensure_ascii=False,
            )},
        ]
        req = request.Request(
            endpoint,
            data=json.dumps({**profile, "messages": messages}).encode("utf-8"),
            headers={"Authorization": "apikey " + secret, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with opener.open(req, timeout=SCOPE_ROUTER_TIMEOUT_SECONDS) as response:
                raw = response.read(16385)
            if len(raw) > 16384:
                return "FINANCIAL"
            doc = json.loads(raw)
            content = doc["choices"][0]["message"]["content"]
            return _parse_scope_route(content)
        except Exception:
            logging.getLogger(__name__).warning("ARVAN_SCOPE_ROUTER_FALLBACK_TO_RAG")
            return "FINANCIAL"

    return classify


class LiveAnswerStore:
    """Durable results keyed by the authenticated owner and original question."""

    def __init__(self, folder):
        self.path = private_database(folder, "answers.sqlite3")
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS answers (
                owner TEXT NOT NULL, conversation TEXT NOT NULL, message TEXT NOT NULL,
                attempt TEXT NOT NULL, result TEXT NOT NULL, metadata TEXT NOT NULL,
                PRIMARY KEY (owner, conversation, message)
            )""")
            conn.commit()

    def save(self, binding, message, result, producer, *, deadline=None):
        metadata = {key: producer[key] for key in
                    ("model", "usage", "semantic_support", "locator_openability")
                    if key in producer}
        metadata.update({key: producer[key] for key in
                         ("cache_hit", "contextualized", "failure_code", "evidence_checked")
                         if key in producer})
        remaining = 5 if deadline is None else min(5, deadline - monotonic())
        if remaining <= 0:
            raise TimeoutError()
        with closing(sqlite3.connect(self.path, timeout=remaining)) as conn, conn:
            saved = conn.execute("""INSERT INTO answers VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner,conversation,message) DO UPDATE SET
                    attempt=excluded.attempt,result=excluded.result,metadata=excluded.metadata
                WHERE answers.attempt<>excluded.attempt
                  AND json_extract(answers.result,'$.state')<>'READY'""",
                         (binding.owner_user_id, binding.resolved_conversation_id,
                          message, binding.attempt_id, json.dumps(result),
                          json.dumps(metadata)))
            if deadline is not None and monotonic() >= deadline:
                raise TimeoutError()
            if saved.rowcount != 1:
                raise sqlite3.IntegrityError("live result already finalized")

    def read(self, owner, conversation, messages):
        if not messages:
            return {}
        placeholders = ", ".join("?" for _ in messages)
        with closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute(
                "SELECT message, attempt, result, metadata FROM answers "
                f"WHERE owner = ? AND conversation = ? AND message IN ({placeholders})",
                (owner, conversation, *messages)).fetchall()
        results = {}
        for message, attempt, payload, metadata in rows:
            result = json.loads(payload)
            # Older context-free follow-ups were saved without producer metadata.
            if (result["outcome"] == "NO_ANSWER"
                    and json.loads(metadata) == {"cache_hit": False, "contextualized": False}):
                result = clarification_result()
            results[message] = (attempt, result)
        return results


    def answered_messages(self, owner, conversation):
        with closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute("""SELECT message FROM answers WHERE owner=? AND conversation=?
                AND json_extract(result, '$.outcome')='ANSWER'""",
                (owner, conversation)).fetchall()
        return [row[0] for row in rows]


def _response_cache_version(worker_version, gateway_source):
    return hashlib.sha256(worker_version.encode() + gateway_source +
                          ARVAN_ANSWER_MODEL.encode() + b"|grounded-cache-v30").hexdigest()


class ArvanLiveDispatch:
    def __init__(self, worker_socket, generate, store=None, *, rewrite=None, scope_router=None, orchestrator=None,
                 enrichment=None, hybrid=None):
        self.worker_socket = worker_socket
        self.generate = generate
        self.store = store
        self.rewrite = rewrite
        self.scope_router = scope_router
        self.orchestrator = orchestrator
        self.enrichment = enrichment
        self.hybrid = hybrid
        self.attempt_knowledge = {}
        self.retrieval_fingerprint = None
        self.telemetry = None
        self.attempt_ids = {}
        self.attempt_deadlines = {}
        self.attempt_cards = {}
        self.attempt_financial = {}
        self.cache = None
        self.semantic_cache = None
        self.relevance_enabled = False
        self.quota = None
        self.slots = BoundedSemaphore(4)
        self.active_owners = set()
        self.producer_issue_category = None
        self.retrieval = ThreadPoolExecutor(max_workers=1)
        self.generation = ThreadPoolExecutor(max_workers=2)
        self.routing = ThreadPoolExecutor(max_workers=2)
        self.lock = Lock()
        self.results = {}
        self.completions = {}
        self.cancelled = set()
        self.expiry = None
        self.closed = False

    @classmethod
    def from_environment(cls, environ, *, cache_ttl=604800):
        root = Path(environ.get("ARVAN_INPUT_REPO", ""))
        engine_file = Path(environ.get("ARVAN_ENGINE_FILE", ""))
        diagnostic_root = Path(environ.get("ARVAN_DIAGNOSTIC_ROOT", ""))
        scratch = Path(environ.get("ARVAN_API_SCRATCH", ""))
        worker_socket = Path(environ.get("ARVAN_WORKER_SOCKET", ""))
        credentials = Path(environ.get("CREDENTIALS_DIRECTORY", ""))
        gateway_settings = credentials / "arvan-gateway"
        for path in (root, engine_file, diagnostic_root, scratch, worker_socket, gateway_settings):
            if not path.is_absolute():
                raise DispatchClaimDenied()
        for path, kind in ((gateway_settings, stat.S_ISREG), (scratch, stat.S_ISDIR),
                           (worker_socket, stat.S_ISSOCK)):
            info = path.lstat()
            if (not kind(info.st_mode) or info.st_uid not in {0, os.geteuid()}
                    or info.st_mode & 0o077):
                raise DispatchClaimDenied()
        if not os.access(gateway_settings, os.R_OK):
            raise DispatchClaimDenied()

        # Import only the reviewed deployment overlay and verify upstream bytes first.
        infra = Path(__file__).resolve().parents[3] / "infra/nb23-v4"
        sys.path.insert(0, str(infra))
        try:
            from arvan_gateway import (
                metadata_issues, overlay_generation, producer_issue_category, thread_guidance,
            )
            from worker import ENGINE_SHA
        finally:
            sys.path.remove(str(infra))
        source = engine_file.read_bytes()
        if hashlib.sha256(source).hexdigest() != ENGINE_SHA:
            raise DispatchClaimDenied()
        def answer_system_prompt(*, reasoning_retry=False):
            return grounded_answer_prompt(
                ANSWER_SYSTEM_PROMPT, CITATION_REPAIR_GUIDANCE if reasoning_retry else "")

        def answer_metadata_issues(doc, message, usage, profile):
            return [issue for issue in metadata_issues(doc, message, usage, profile)
                    if issue not in {"REASONING_COUNT_MISSING", "REASONING_TOKENS_NONZERO"}]

        namespace = {"__name__": "arvan_pinned_engine", "metadata_issues": answer_metadata_issues,
                     "ARVAN_ANSWER_MODEL": ARVAN_ANSWER_MODEL, "answer_profile": answer_profile,
                     "thread_guidance": thread_guidance, "answer_system_prompt": answer_system_prompt,
                     "COMPLETION_TOKEN_LIMIT": COMPLETION_TOKEN_LIMIT,
                     "provider_usage_issue": provider_usage_issue, "generation_context": generation_context}
        patched = overlay_generation(source.decode()).replace(
            "check_context(context) + (thread_guidance",
            "check_context(generation_context(context, evidence, source)) + (thread_guidance", 1)
        generation_source = overlay_answer_recovery(overlay_provider_usage(patched))
        exec(compile(generation_source, str(engine_file), "exec"), namespace)

        def generate(source, attempt_id, turns=(), *, review=None):
            def call(timeout, retry, check_context=lambda text: text, remaining=None):
                from src.phase3.rag_runtime.provider_generation import metered_generation
                with metered_generation("repair" if retry else "answer", source, turns) as (begin, meter_payload), TemporaryDirectory(dir=scratch) as outputs:
                    def before_request():
                        begin()
                        return remaining() if remaining else timeout
                    def capture_context(text):
                        checked = check_context(text)
                        meter_payload["context"] = checked
                        meter_payload["system"] = answer_system_prompt(reasoning_retry=retry)
                        return checked
                    return namespace["generate"](
                        root, Path(outputs), source, attempt_id, turns=turns,
                        diagnostic_root=diagnostic_root, gateway_settings=gateway_settings,
                        provider_timeout=before_request, reasoning_retry=retry, check_context=capture_context)

            def retry(operation):
                return generate_with_bounded_retry(
                    operation, (*REASONING_REVIEW_REASONS, *PROVIDER_RESPONSE_ISSUES, *USAGE_REVIEW_REASONS),
                    producer_issue_category)

            if review is None:
                producer = retry(call)
            else:
                extra = source.get("_enrichment_chunks", ())
                reviewed = {**source, "top10": [*source["top10"], *[
                    {"chunk_id": chunk.chunk_id} for chunk in extra
                ]]} if extra else source
                producer = generate_with_relevance(call, retry, review=review, source=reviewed,
                                                   transport=relevance_transport, model=ARVAN_ANSWER_MODEL)
            return apply_answer_link_policy(producer)

        state = Path(environ.get("STATE_DIRECTORY", ""))
        if not state.is_absolute():
            raise DispatchClaimDenied()
        from src.phase4.orchestrator.router import Orchestrator, gateway_transport

        personalizer = None
        try:
            settings = _pinned_gateway_settings(diagnostic_root, gateway_settings)
            transport = gateway_transport(*settings)
            relevance_transport = gateway_transport(*settings, "relevance")
            personalizer = GatewayPersonalizationAdapter(
                ARVAN_ANSWER_MODEL, gateway_transport(*settings, "hybrid_personalization"))
        except (ValueError, KeyError, TypeError, OSError):
            def transport(payload, timeout):
                raise ValueError("ORCHESTRATOR_GATEWAY_UNAVAILABLE")
            relevance_transport = transport

        orchestrator = Orchestrator(model=ARVAN_ANSWER_MODEL, transport=transport,
                                    rewrite_follow_up=rewrite_follow_up)
        service = cls(worker_socket, generate, LiveAnswerStore(state),
                      rewrite=rewrite_follow_up, orchestrator=orchestrator,
                      enrichment=configured_retrieval(environ), hybrid=HybridCachePersonalizer(personalizer))
        service.relevance_enabled = True
        service.producer_issue_category = producer_issue_category
        if service._exchange({"probe": True}, 5) != {"ready": True}:
            raise DispatchClaimDenied()
        worker_version = service._exchange({"version": True}, 5).get("fingerprint")
        if not isinstance(worker_version, str) or not re.fullmatch(r"[0-9a-f]{64}", worker_version):
            raise DispatchClaimDenied()
        service.retrieval_fingerprint = worker_version
        version = _response_cache_version(worker_version, (infra / "arvan_gateway.py").read_bytes())
        prompt_version = hashlib.sha256(answer_system_prompt(reasoning_retry=True).encode()).hexdigest()
        version = f"{version}:{POLICY_VERSION}:{prompt_version}"
        service.cache = ResponseCache(state, cache_ttl, version)
        service.semantic_cache = ResponseCache(state, cache_ttl, f"{version}:{SEMANTIC_VERSION}")
        service.telemetry = AttemptTelemetry(state)
        return service

    def _exchange(self, payload, timeout):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(timeout)
            sock.connect(str(self.worker_socket))
            sock.sendall(json.dumps(payload, ensure_ascii=False).encode() + b"\n")
            with sock.makefile("rb") as pipe:
                response = pipe.readline(MAX_SOURCE_BYTES + 1)
        if not response.endswith(b"\n") or len(response) > MAX_SOURCE_BYTES:
            raise DispatchClaimDenied()
        return json.loads(response)

    def reserve_slot(self, owner):
        with self.lock:
            if self.closed or owner in self.active_owners or not self.slots.acquire(blocking=False):
                return False
            self.active_owners.add(owner)
            return True

    def release_slot(self, owner):
        with self.lock:
            if owner in self.active_owners:
                self.active_owners.remove(owner)
                self.slots.release()

    def _observe(self, action, *args, **kwargs):
        if self.telemetry is not None:
            try:
                getattr(self.telemetry, action)(*args, **kwargs)
            except sqlite3.Error:
                logging.getLogger(__name__).warning("ARVAN_TELEMETRY_WRITE_FAILED")

    def record_busy(self, request_id):
        # Admission denied before T1/T2 has a server request ID but no attempt ID.
        self._observe("start", request_id, kind="admission")
        self._observe("finish", request_id, "ENGINE_BUSY")

    @contextmanager
    def _measure(self, binding, stage):
        started = monotonic()
        try:
            yield
        finally:
            self._observe("timing", binding.attempt_id, stage, monotonic() - started)

    def cancel(self, binding):
        key = binding.digest()
        with self.lock:
            if key in self.attempt_ids:
                self.cancelled.add(key)
        self._finish(key, self._result("CANCELLED"))

    def _is_cancelled(self, key):
        with self.lock:
            return key in self.cancelled or key not in self.attempt_ids

    def _deadline(self, key):
        with self.lock:
            entry = self.attempt_deadlines.get(key)
            if entry is None or entry[0] <= monotonic():
                raise TimeoutError()
            return entry[0]

    @staticmethod
    def _owner_projection(result, financial, cards):
        if result["state"] != "READY" or result.get("reply") == OUT_OF_SCOPE_REPLY:
            return result
        if financial:
            result = {**result, "financial_gate": financial}
            for field in ("memory_updates", "chat_actions", "positioning_question"):
                if field in financial:
                    result[field] = financial[field]
        projected = [*(financial or {}).get("ui_cards", []), *(cards or [])]
        if projected:
            result = {**result, "ui_cards": projected}
        return result

    def _save_ready(self, key, binding, message_id, result, metadata):
        with self.lock:
            cards = self.attempt_cards.get(key)
            financial = self.attempt_financial.get(key)
        result = self._owner_projection(result, financial, cards)
        with self._measure(binding, "save_ms"):
            self.store.save(binding, message_id, result, metadata, deadline=self._deadline(key))

    def _submit(self, executor, target, key, binding, *args):
        try:
            self._deadline(key)
        except TimeoutError:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_TIMEOUT")
            return
        queued = monotonic()

        def run():
            try:
                self._deadline(key)
            except TimeoutError:
                self._finish(key, self._result("UNKNOWN"), reason="LIVE_TIMEOUT")
                return
            elapsed = monotonic() - queued
            self._observe("timing", binding.attempt_id, "queue_ms", elapsed)
            if self._is_cancelled(key):
                self._finish(key, self._result("UNKNOWN"), reason="USER_CANCELLED")
                return
            if elapsed >= QUEUE_WAIT_SECONDS:
                self._finish(key, self._result("UNKNOWN"), reason="LIVE_QUEUE_TIMEOUT")
                return
            target(key, binding, *args)

        future = executor.submit(copy_context().run, run)

        def expire():
            if future.cancel():
                self._observe("timing", binding.attempt_id, "queue_ms", monotonic() - queued)
                self._finish(key, self._result("UNKNOWN"), reason="LIVE_QUEUE_TIMEOUT")

        watchdog = Timer(max(0, QUEUE_WAIT_SECONDS - (monotonic() - queued)), expire)
        watchdog.daemon = True
        future.add_done_callback(lambda _: watchdog.cancel())
        watchdog.start()

    def enqueue(self, permit, binding, question, message_id=None, turns=(), *,
                on_complete=None, slot=None, context_loader=None, presentation_loader=None, financial_gate=None):
        if (not isinstance(permit, CommittedDispatchPermit)
                or binding.attempt_id != permit.binding.engine_request_id
                or binding.attempt_request_id != permit.binding.product_request_id
                or binding.owner_user_id != permit.owner_id
                or binding.attempt_trace_id != permit.binding.trace_id):
            raise DispatchClaimDenied()
        key = binding.digest()
        watchdog = Timer(LIVE_ATTEMPT_TIMEOUT_SECONDS, self._finish,
                         (key, self._result("UNKNOWN")),
                         {"reason": "LIVE_TIMEOUT", "deadline_expired": True})
        watchdog.daemon = True
        with self.lock:
            if self.closed or key in self.results:
                raise DispatchClaimDenied()
            reservation = slot or binding.owner_user_id
            if slot is not None:
                resolved = (binding.owner_user_id, binding.resolved_conversation_id)
                if slot not in self.active_owners or (resolved != slot and resolved in self.active_owners):
                    raise DispatchClaimDenied()
                self.active_owners.remove(slot)
                self.active_owners.add(resolved)
                reservation = resolved
            self.results[key] = (None, self._result("PENDING"))
            self.attempt_ids[key] = (binding.attempt_id, reservation)
            self.attempt_deadlines[key] = (monotonic() + LIVE_ATTEMPT_TIMEOUT_SECONDS, watchdog)
            if on_complete is not None:
                self.completions[key] = on_complete
        self._observe("start", binding.attempt_id)
        watchdog.start()
        try:
            if self.orchestrator is not None:
                self._submit(self.routing, self._orchestrate, key, binding, message_id, question, turns,
                             context_loader, presentation_loader, financial_gate)
                return
            contextual = is_follow_up(question) and (bool(turns) or not _has_financial_cue(question))
            reply = conversational_reply(question)
            if (contextual and not turns) or reply:
                result = (clarification_result() if reply is None else
                          {"state": "READY", "outcome": "CONVERSATIONAL", "claims": [], "reply": reply})
                try:
                    if self.store is not None:
                        self._save_ready(key, binding, message_id, result, {
                            "cache_hit": False, "contextualized": False})
                except (sqlite3.Error, TimeoutError) as exc:
                    self._finish(key, self._result("UNKNOWN"),
                                 reason="LIVE_TIMEOUT" if isinstance(exc, TimeoutError) else "LIVE_SAVE_ERROR")
                else:
                    self._finish(key, result)
            elif turns and contextual:
                self._submit(self.generation, self._contextualize, key, binding, message_id, question, turns)
            else:
                self._schedule_retrieval(key, binding, message_id, question, ())
        except Exception:
            # Queue ownership stays with the sender until submit succeeds.
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_QUEUE_ERROR", release=slot is not None)
            raise DispatchClaimDenied() from None

    def _orchestrate(self, key, binding, message_id, question, turns, context_loader=None,
                     presentation_loader=None, financial_gate=None):
        try:
            summary, local_reply, style = "", None, ""
            presentation, financial = None, None
            hypothetical = is_hypothetical(question)
            if presentation_loader is not None:
                presentation = presentation_loader(binding.owner_user_id, question)
                summary, local_reply = ("" if hypothetical else presentation.summary), presentation.local_reply
                style = style_instruction(getattr(presentation, "answer_style", "standard"))
                cards = ([card for card in presentation.ui_cards if card.get("origin") == "message"]
                         if hypothetical else presentation.ui_cards)
                if cards or not hypothetical:
                    with self.lock:
                        if key not in self.attempt_ids:
                            return
                        self.attempt_cards[key] = cards
            elif context_loader is not None and not hypothetical:
                try:
                    summary = context_loader(binding.owner_user_id)
                except Exception:
                    logging.getLogger(__name__).warning("PHASE4_CHAT_CONTEXT_UNAVAILABLE")
            cache_checked = self.hybrid is None and self.enrichment is None and financial_gate is None and bool(self.cache) and not turns and not summary and not style and local_reply is None
            if cache_checked:
                query = " ".join(question.split())
                if self._complete_from_cache(key, binding, message_id, query, turns,
                                             self._shared_query(query, turns)):
                    return
            decision = (self.orchestrator.route(question, turns, trace_id=binding.attempt_trace_id)
                        if local_reply is None or financial_gate is not None else None)
            if self._is_cancelled(key):
                self._finish(key, self._result("UNKNOWN"), reason="USER_CANCELLED")
                return
            if decision is not None and decision.intent == "OUT_OF_SCOPE":
                with self.lock:
                    self.attempt_cards.pop(key, None)
                local_reply = None
            if financial_gate is not None:
                financial = financial_gate(decision)
                if financial:
                    with self.lock:
                        if key not in self.attempt_ids:
                            return
                        self.attempt_financial[key] = financial
                    if financial.get("advisory_query") and decision.intent != "INVESTMENT_SIGNAL_GUARDRAIL":
                        decision = replace(decision, action="CALL_RAG", intent="FINANCIAL_KB",
                                           standalone_query=financial["advisory_query"], retrieval_queries=())
                        # Owner-specific mixed turns cannot enter the shared answer cache.
                        summary = summary or "درخواست مالی شخصی در همین نوبت بررسی شد."
                    elif financial.get("continue_advisory") and decision.action == "CALL_RAG":
                        summary = summary or "درخواست مالی شخصی در همین نوبت بررسی شد."
                    else:
                        result = {"state": "READY", "outcome": "CLARIFICATION" if financial.get("clarification") else "CONVERSATIONAL",
                                  "claims": [], "reply": financial["reply"] + (
                                      "\n\n" + decision.reply_text if decision.safety_flag == "NO_SIGNAL" and decision.reply_text else ""),
                                  "widgets": financial.get("widgets", [])}
                        if self.store:
                            self._save_ready(key, binding, message_id, result, {"cache_hit": False})
                        self._finish(key, result)
                        return
                elif local_reply is not None:
                    decision = None
            if decision is not None and decision.action == "CALL_RAG":
                knowledge = self._plan_knowledge(
                    key, binding, question, decision, presentation, financial, turns, hypothetical, summary)
                if knowledge and knowledge.exact_key and knowledge.version is not None:
                    for query, cache in ((knowledge.exact_key, self.cache),
                                         (knowledge.semantic_key, self.semantic_cache)):
                        if query and cache and self._complete_from_cache(
                            key, binding, message_id, query, (), True, cache=cache, knowledge=knowledge,
                        ):
                            return
                if decision.qualitative_facts:
                    # Even with profile opt-out, a personal declaration is not a public cache key.
                    cache_checked = True
                    summary = summary or "در این نوبت اطلاعات شخصی مطرح شد."
                canonical = semantic_key(
                    question, decision.standalone_query, decision.retrieval_queries, decision.intent,
                    contextual=bool(turns or summary or style or decision.fallback_used or decision.qualitative_facts),
                )
                if not knowledge and canonical and self.semantic_cache and self._complete_from_cache(
                        key, binding, message_id, canonical, (), True, cache=self.semantic_cache):
                    return
                review = (ReviewRequest(question, decision.standalone_query, decision.intent,
                                        len(decision.retrieval_queries) == 2, canonical)
                          if self.relevance_enabled else None)
                generation_turns = turns
                if summary:
                    generation_turns = (*turns, {
                        "question": "خلاصهٔ زندهٔ سلامت مالی کاربر",
                        "answer": summary,
                    })
                if style:
                    generation_turns = (*generation_turns, {
                        "question": "ترجیح ذخیره‌شدهٔ کاربر برای شیوهٔ پاسخ",
                        "answer": style,
                    })
                if knowledge and knowledge.exact_key:
                    generation_turns = ()
                self._schedule_retrieval(key, binding, message_id, decision.standalone_query,
                                         generation_turns, cache_checked=bool(knowledge) or cache_checked or bool(summary or style),
                                         retrieval_queries=decision.retrieval_queries, review=review)
                return
            outcome = "CLARIFICATION" if decision is not None and decision.action == "CLARIFY" else "CONVERSATIONAL"
            reply = decision.reply_text if decision is not None else local_reply
            result = {"state": "READY", "outcome": outcome, "claims": [], "reply": reply}
            if self.store is not None:
                self._save_ready(key, binding, message_id, result, {
                    "cache_hit": False, "contextualized": False,
                })
            self._finish(key, result)
        except PlanQuotaExceeded:
            self._finish(key, self._result("UNKNOWN"), reason="PLAN_QUOTA_EXCEEDED")
        except TimeoutError:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_TIMEOUT")
        except sqlite3.Error:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_SAVE_ERROR")
        except Exception:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_EXECUTION_ERROR")

    def _version(self):
        return self.enrichment.version() if self.enrichment is not None else "frozen"

    def _plan_knowledge(self, key, binding, question, decision, presentation, financial, turns, hypothetical, summary):
        if self.hybrid is None and self.enrichment is None:
            return None
        plan = KnowledgeTurn(self._version(), trace_id=binding.attempt_trace_id)
        contextual = (bool(turns) or hypothetical or is_follow_up(question)
                      or getattr(presentation, "documents_enabled", False)
                      or bool(financial and (financial.get("advisory_query") or financial.get("memory_updates")))
                      or bool(summary and presentation is None))
        if self.hybrid is not None:
            plan.exact_key, plan.semantic_key = self.hybrid.keys(question, decision, contextual=contextual)
            if plan.exact_key and getattr(presentation, "profile_enabled", False) and presentation.summary:
                loader = getattr(presentation, "private_brief_loader", None)
                try:
                    brief = loader() if loader else None
                    if brief is not None or not loader:
                        plan.private = PrivateContext(presentation.summary, brief)
                except Exception:
                    logging.getLogger(__name__).warning("PHASE4_PRIVATE_CONTEXT_UNAVAILABLE")
        with self.lock:
            if key in self.attempt_ids:
                self.attempt_knowledge[key] = plan
        return plan

    def _knowledge(self, key):
        with self.lock:
            return self.attempt_knowledge.get(key)

    def _enrich(self, key, source):
        plan = self._knowledge(key)
        if self.enrichment is None or plan is None or plan.version is None:
            return source
        hits = self.enrichment.search(source["question"])
        if hits is None:
            plan.degraded = True
            return source
        if not hits:
            return source
        if self._version() != plan.version:
            plan.degraded = True
            return source
        merged = self.enrichment.merge(source, hits)
        plan.enrichment_hits_count += len(merged.get("_enrichment_chunks", ()))
        return merged

    def _contextualize(self, key, binding, message_id, question, turns):
        try:
            with self._measure(binding, "rewrite_ms"):
                query = self.rewrite(question, turns)
            if (not self._shared_query(question, ()) and
                    normalized_query(query) == normalized_query(question)):
                raise DispatchClaimDenied()
            self._schedule_retrieval(key, binding, message_id, query, turns)
        except TimeoutError:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_TIMEOUT")
        except Exception:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_EXECUTION_ERROR")

    @staticmethod
    def _shared_query(query, turns):
        # A standalone first question must include a subject, not merely
        # an unresolved reference carried from outside the conversation.
        return not turns and not is_follow_up(query)

    def _complete_from_cache(self, key, binding, message_id, question, turns, share, *, cache=None, knowledge=None):
        cache = self.cache if cache is None else cache
        result = None

        def validate_cached(payload):
            nonlocal result
            result, _ = self._project(binding, payload)
            return result["state"] == "READY" and result["outcome"] == "ANSWER"

        try:
            cached, event, reason = cache.lookup(
                knowledge.cache_key(question) if knowledge else question,
                contextual=not share, validate=validate_cached)
        except sqlite3.Error:
            cached, event, reason = None, "cache_fallback", "CACHE_STORE_UNAVAILABLE"
        logging.getLogger(__name__).warning("ARVAN_CACHE %s", json.dumps({
            "event": event, "reason": reason, "version": cache.version,
            "intent": "STANDALONE" if share else "FOLLOW_UP", "memory_turns": len(turns),
            "request_id": binding.attempt_request_id, "trace_id": binding.attempt_trace_id,
        }))
        if cached is None:
            return False
        if knowledge:
            result, applied = self.hybrid.apply(self._tag_frozen(result), knowledge.private)
            current = self._version()
            if current != knowledge.version:
                knowledge.version = current
                return False
            knowledge.hybrid_cache_hit = knowledge.worker_skipped = True
            knowledge.personalization_applied = applied
        if self._is_cancelled(key):
            self._finish(key, self._result("UNKNOWN"), reason="USER_CANCELLED")
            return True
        try:
            self._save_ready(key, binding, message_id, result, {
                **cached, "cache_hit": True, "contextualized": False})
        except (sqlite3.Error, TimeoutError) as exc:
            self._finish(key, self._result("UNKNOWN"),
                         reason="LIVE_TIMEOUT" if isinstance(exc, TimeoutError) else "LIVE_SAVE_ERROR")
        else:
            self._finish(key, result)
        return True

    def _schedule_retrieval(self, key, binding, message_id, question, turns, *, cache_checked=False,
                            retrieval_queries=(), review=None):
        if self._is_cancelled(key):
            self._finish(key, self._result("UNKNOWN"), reason="USER_CANCELLED")
            return
        share = self._shared_query(question, turns)
        knowledge = self._knowledge(key)
        if knowledge is not None:
            share = bool(knowledge.exact_key and knowledge.version is not None)
        if self.cache and not cache_checked and self._complete_from_cache(
                key, binding, message_id, question, turns, share):
            return
        if (self.orchestrator is None and self.scope_router is not None and share and self.store is not None
                and len(question) <= 400 and not _has_financial_cue(question)):
            self._submit(self.routing, self._route_and_retrieve, key, binding, message_id, question, turns, share)
            return
        variants = search_variants(question, retrieval_queries)
        if variants or review is not None:
            self._submit(self.retrieval, self._retrieve, key, binding, message_id, question, turns, share,
                         variants, len(retrieval_queries) == 2, review)
            return
        self._submit(self.retrieval, self._retrieve, key, binding, message_id, question, turns, share)

    def _route_and_retrieve(self, key, binding, message_id, question, turns, share):
        if self._is_cancelled(key):
            self._finish(key, self._result("UNKNOWN"), reason="USER_CANCELLED")
            return
        try:
            with self._measure(binding, "rewrite_ms"):
                route = self.scope_router(question, turns)
        except Exception:
            route = "FINANCIAL"
        # Local rules own greeting and identity replies. A scope rejection
        # from the classifier needs an explicit nonfinancial topic.
        if route != "OUT_OF_SCOPE" or not _EXPLICIT_SCOPE_TOPICS.search(normalized_query(question)):
            route = "FINANCIAL"
        logging.getLogger(__name__).info("ARVAN_SCOPE_ROUTER route=%s", route)
        if self._is_cancelled(key):
            self._finish(key, self._result("UNKNOWN"), reason="USER_CANCELLED")
            return
        if route == "OUT_OF_SCOPE":
            result = {"state": "READY", "outcome": "CONVERSATIONAL", "claims": [],
                      "reply": OUT_OF_SCOPE_REPLY}
            try:
                self._save_ready(key, binding, message_id, result, {
                    "cache_hit": False, "contextualized": False})
            except (sqlite3.Error, TimeoutError) as exc:
                self._finish(key, self._result("UNKNOWN"),
                             reason="LIVE_TIMEOUT" if isinstance(exc, TimeoutError) else "LIVE_SAVE_ERROR")
            else:
                self._finish(key, result)
            return
        try:
            self._submit(self.retrieval, self._retrieve, key, binding, message_id, question, turns, share)
        except DispatchClaimDenied:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_QUEUE_ERROR")

    def _retrieve_source(self, binding, question, timeout):
        attempt_id = binding.attempt_id
        if timeout <= 0:
            raise TimeoutError()
        reply = self._exchange({"attempt_id": attempt_id, "question": question}, timeout)
        if reply["attempt_id"] != attempt_id or reply["source"]["question"] != question.strip():
            raise DispatchClaimDenied()
        if self.orchestrator is not None:
            from src.phase4.orchestrator.retrieval_telemetry import emit_retrieval_observation

            try:
                emit_retrieval_observation(binding, reply["source"], self.retrieval_fingerprint)
            except Exception:
                logging.getLogger(__name__).warning("PHASE4_RETRIEVAL_TELEMETRY_FAILED")
        return reply["source"]

    def _retrieve(self, key, binding, message_id, question, turns, share, variants=(), multipart=False,
                  review=None):
        try:
            sources = ()
            with self._measure(binding, "retrieval_ms"):
                deadline = self._deadline(key)
                extra_cutoff = deadline - GENERATION_RESERVE_SECONDS
                if variants and extra_cutoff - monotonic() >= 2 * VARIANT_RETRIEVAL_TIMEOUT_SECONDS:
                    first, second = variants
                    first_timeout = (VARIANT_RETRIEVAL_TIMEOUT_SECONDS if multipart
                                     else WORKER_RESPONSE_TIMEOUT_SECONDS)
                    source = self._retrieve_source(binding, first, min(
                        first_timeout, extra_cutoff - monotonic()))
                    if self._is_cancelled(key):
                        return
                    try:
                        alternate = self._retrieve_source(binding, second, min(
                            VARIANT_RETRIEVAL_TIMEOUT_SECONDS, extra_cutoff - monotonic()))
                    except (TimeoutError, OSError, DispatchClaimDenied, KeyError, TypeError, ValueError):
                        if multipart:
                            raise
                        logging.getLogger(__name__).info("PHASE4_OPTIONAL_RETRIEVAL_UNAVAILABLE")
                    else:
                        sources = (source, alternate) if multipart else (alternate, source)
                else:
                    source = self._retrieve_source(binding, question, min(
                        deadline - monotonic(), WORKER_RESPONSE_TIMEOUT_SECONDS))
            if sources:
                sources = tuple(self._enrich(key, part) for part in sources)
            else:
                source = self._enrich(key, source)
            if sources:
                shared_variant = self._knowledge(key) is not None and share and not multipart
                self._submit(self.generation, self._generate, key, binding, message_id, sources[0], turns,
                             shared_variant, sources[1], multipart, review)
            elif review is not None:
                self._submit(self.generation, self._generate, key, binding, message_id, source, turns, share,
                             None, False, review)
            else:
                self._submit(self.generation, self._generate, key, binding, message_id, source, turns, share)
        except TimeoutError:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_TIMEOUT")
        except Exception:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_EXECUTION_ERROR")

    @staticmethod
    def _tag_frozen(result):
        if result["outcome"] != "ANSWER":
            return result
        return {**result, "claims": [claim if "provenance" in claim else
                                    {**claim, "provenance": {"source_kind": "frozen"}}
                                    for claim in result["claims"]]}

    def _project(self, binding, producer):
        with self._measure(binding, "contract_gate_ms"):
            try:
                result = public_result(producer)
                if result["state"] != "REVIEW_REQUIRED":
                    return result, None
                for reason in ("RETURNED_MODEL_REVIEW", *REASONING_REVIEW_REASONS,
                               *PROVIDER_RESPONSE_ISSUES, *USAGE_REVIEW_REASONS, NON_REASONING_REVIEW, "REASONING_MISSING_OR_NONZERO"):
                    if reason in producer["issues"]:
                        return result, reason
                for issue in producer["issues"]:
                    if isinstance(issue, str) and issue in REVIEW_REASONS:
                        return result, issue
                    if self.producer_issue_category is not None:
                        category = self.producer_issue_category(issue)
                        if category:
                            return result, category
                return result, "PRODUCER_EVIDENCE_OR_FORMAT"
            except (DispatchClaimDenied, KeyError, TypeError, IndexError, AttributeError):
                return self._result("REVIEW_REQUIRED"), "INVALID_PROJECTION"

    def _generate(self, key, binding, message_id, source, turns, share, alternate=None, multipart=False,
                  review=None):
        review_reason = None
        knowledge = self._knowledge(key)
        provenance = {chunk.chunk_id: chunk.citation() for part in (source, alternate) if part is not None
                      for chunk in part.get("_enrichment_chunks", ())}
        try:
            deadline = self._deadline(key)
            evidence_deadline = deadline - max(0, LIVE_ATTEMPT_TIMEOUT_SECONDS - LIVE_EVIDENCE_REVIEW_SECONDS)
            def generate(part, cutoff, evidence_cutoff):
                with provider_request_context(binding.attempt_request_id, binding.attempt_trace_id,
                                              deadline=cutoff, evidence_deadline=evidence_cutoff):
                    if review is not None:
                        return self.generate(part, binding.attempt_id, turns, review=review)
                    return (self.generate(part, binding.attempt_id, turns) if turns
                            else self.generate(part, binding.attempt_id))

            with self._measure(binding, "generation_ms"):
                if alternate is None:
                    producer = generate(source, deadline, evidence_deadline)
                else:
                    if self._is_cancelled(key):
                        return
                    # The first call cannot spend the time reserved for a second answer.
                    midpoint = (deadline + monotonic()) / 2
                    producer = generate(source, midpoint, midpoint)
                    if self._is_cancelled(key):
                        return
                    missing = evidence_missing(producer)
                    scope_review = producer.get("relevance_status") in {"AMBIGUOUS", "OUT_OF_SCOPE"}
                    if ((missing and (multipart or not scope_review))
                            or (multipart and not producer["issues"] and producer["outcome"] == "ANSWER")):
                        second = generate(alternate, deadline, deadline)
                        producer = compose_parts((producer, second)) if multipart else second
            if self._is_cancelled(key):
                self._finish(key, self._result("UNKNOWN"), reason="USER_CANCELLED")
                return
            if provenance:
                if self._version() != knowledge.version:
                    # An in-flight rollback cannot publish an answer based on superseded evidence.
                    knowledge.degraded = True
                    knowledge.enrichment_hits_count = 0
                    frozen = {key: value for key, value in source.items() if key != "_enrichment_chunks"}
                    if alternate is not None and multipart:
                        second_frozen = {key: value for key, value in alternate.items() if key != "_enrichment_chunks"}
                        midpoint = (deadline + monotonic()) / 2
                        producer = compose_parts((generate(frozen, midpoint, midpoint),
                                                  generate(second_frozen, deadline, deadline)))
                    else:
                        producer = generate(frozen, deadline, deadline)
                elif isinstance(producer.get("claims"), list):
                    for claim in producer["claims"]:
                        citation = claim.get("citation", {})
                        if citation.get("chunk_id") in provenance:
                            citation["provenance"] = provenance[citation["chunk_id"]]
            status = producer.get("relevance_status")
            if status == "AMBIGUOUS":
                result = clarification_result()
            elif status == "OUT_OF_SCOPE":
                result = {"state": "READY", "outcome": "CONVERSATIONAL", "claims": [],
                          "reply": OUT_OF_SCOPE_REPLY}
            else:
                result, review_reason = self._project(binding, producer)
            if knowledge:
                result = self._tag_frozen(result)
            if knowledge and knowledge.exact_key and self.hybrid is not None:
                result, knowledge.personalization_applied = self.hybrid.apply(result, knowledge.private)
                if provenance and not knowledge.degraded and self._version() != knowledge.version:
                    knowledge.degraded = True
                    knowledge.enrichment_hits_count = 0
                    knowledge.personalization_applied = False
                    frozen = {key: value for key, value in source.items() if key != "_enrichment_chunks"}
                    producer = generate(frozen, deadline, deadline)
                    result, review_reason = self._project(binding, producer)
                    result = self._tag_frozen(result)
            if self.store and result["state"] == "READY":
                self._save_ready(key, binding, message_id, result, {
                    **producer, "cache_hit": False, "contextualized": bool(turns),
                    "evidence_checked": True})

        except sqlite3.Error:
            self._finish(key, self._result("UNKNOWN"), reason="LIVE_SAVE_ERROR")
            return
        except PlanQuotaExceeded:
            self._finish(key, self._result("UNKNOWN"), reason="PLAN_QUOTA_EXCEEDED")
            return
        except Exception as exc:
            reason, kind, status = generation_failure(exc)
            logging.getLogger(__name__).warning(
                "ARVAN_GENERATION_FAILED outcome=%s error_kind=%s provider_http_status=%s",
                reason, kind, status)
            self._finish(key, self._result("UNKNOWN"), reason=reason,
                         error_kind=kind, provider_http_status=status)
            return
        if review_reason is not None:
            stage = ("presentation" if review_reason == "ANSWER_BODY_MISSING_AFTER_PROJECTION"
                     else "wire_projection" if review_reason == "INVALID_PROJECTION"
                     else "evidence_validation" if review_reason in {
                         "VERIFIED_SOURCE_MISSING", "QUOTE_NOT_IN_REFERENCED_CHUNK"}
                     else "provider_output")
            _log_unusable(review_reason, stage, binding)
        if knowledge is not None and self.store and share and result["outcome"] == "ANSWER":
            if not knowledge.degraded and self._version() == knowledge.version:
                for query, cache in ((knowledge.exact_key, self.cache),
                                     (knowledge.semantic_key, self.semantic_cache)):
                    if query and cache:
                        try:
                            cache.save(knowledge.cache_key(query), producer, contextual=False)
                        except sqlite3.Error:
                            pass
        if knowledge is None and self.store and self.cache and share and result["outcome"] == "ANSWER":
            try:
                if self.cache.save(source["question"], producer, contextual=False):
                    logging.getLogger(__name__).warning("ARVAN_CACHE %s", json.dumps({
                        "event": "cache_write", "intent": "STANDALONE",
                        "trace_id": binding.attempt_trace_id,
                    }))
            except sqlite3.Error:
                pass  # The answer is already durable.
        if (knowledge is None and self.store and self.semantic_cache and review is not None and review.cache_key
                and not turns and not review.multipart and result["outcome"] == "ANSWER"):
            try:
                self.semantic_cache.save(review.cache_key, producer, contextual=False)
            except sqlite3.Error:
                pass
        self._finish(key, result, review_reason=review_reason)

    @staticmethod
    def _result(state):
        return {"state": state, "outcome": None, "claims": []}

    def _schedule_expiry(self, now):
        deadlines = [deadline for deadline, _ in self.results.values() if deadline is not None]
        if not self.closed and self.expiry is None and deadlines:
            self.expiry = Timer(max(0, min(deadlines) - now), self._expire)
            self.expiry.daemon = True
            self.expiry.start()

    def _expire(self):
        with self.lock:
            self.expiry = None
            now = monotonic()
            self.results = {key: (deadline, result)
                            for key, (deadline, result) in self.results.items()
                            if deadline is None or deadline > now}
            self._schedule_expiry(now)

    def _finish(self, key, result, *, reason="LIVE_EXECUTION_ERROR", release=True,
                review_reason=None, error_kind=None, provider_http_status=None,
                deadline_expired=False):
        if result["state"] == "UNKNOWN":
            result = public_terminal_result(reason)
        with self.lock:
            if key not in self.attempt_ids or (deadline_expired and key not in self.attempt_deadlines):
                return
            entry = self.attempt_deadlines.pop(key, None)
            if entry:
                entry[1].cancel()
                if monotonic() >= entry[0]:
                    reason, result = "LIVE_TIMEOUT", public_terminal_result("LIVE_TIMEOUT")
                    review_reason = error_kind = provider_http_status = None
            completion = self.completions.pop(key, None)
            if key in self.cancelled:
                self.cancelled.remove(key)
                completion = None
                reason = "USER_CANCELLED"
                result = self._result("CANCELLED")
                review_reason = error_kind = provider_http_status = None
            knowledge = self.attempt_knowledge.pop(key, None)
            if knowledge is not None:
                logging.getLogger(__name__).info("PHASE4_KNOWLEDGE %s", json.dumps({
                    "trace_id": knowledge.trace_id, **knowledge.telemetry(),
                }))
            cards = self.attempt_cards.pop(key, None)
            financial = self.attempt_financial.pop(key, None)
            result = self._owner_projection(result, financial, cards)
            attempt_id, owner = self.attempt_ids.pop(key, (None, None))
            if not self.closed:
                if len(self.results) >= MAX_RESULTS:
                    oldest = next((k for k, (deadline, _) in self.results.items()
                                   if deadline is not None), None)
                    if oldest is not None:
                        del self.results[oldest]
                now = monotonic()
                self.results[key] = (now + TTL_SECONDS, result)
                self._schedule_expiry(now)
        try:
            if attempt_id is not None:
                outcome = ("CONTRACT_GATE_HELD" if result["state"] == "REVIEW_REQUIRED"
                           else result["outcome"] or reason)
                self._observe("finish", attempt_id, outcome, review_reason=review_reason,
                              error_kind=error_kind, provider_http_status=provider_http_status)
            if completion is not None:
                completion(result, reason)
        finally:
            if release and owner is not None:
                self.release_slot(owner)

    def history(self, owner, conversation, messages):
        if not self.store:
            return {}
        return {message: result for message, (_, result) in
                self.store.read(owner, conversation, messages).items()}

    def read(self, binding, message_id=None, *, terminal_code=None):
        with self.lock:
            expires, current = self.results.get(binding.digest(), (0, None))
            if expires and expires > monotonic() and current.get("failure") == "TIMEOUT":
                return current
        if self.store and message_id:
            try:
                saved = self.store.read(binding.owner_user_id, binding.resolved_conversation_id,
                                        (message_id,)).get(message_id)
            except sqlite3.Error:
                saved = None
            if saved:
                if saved[0] != binding.attempt_id:
                    return public_terminal_result(terminal_code)
                result = saved[1]
                if result["state"] != "UNKNOWN" or "failure" in result:
                    return result
        with self.lock:
            deadline, result = self.results.get(binding.digest(), (0, None))
            if deadline is None or deadline > monotonic():
                return result
            return public_terminal_result(terminal_code)

    def close(self):
        with self.lock:
            self.closed = True
            self.results.clear()
            for _, watchdog in self.attempt_deadlines.values():
                watchdog.cancel()
            self.attempt_deadlines.clear()
            self.attempt_cards.clear()
            self.attempt_knowledge.clear()
            self.attempt_financial.clear()
            if self.expiry is not None:
                self.expiry.cancel()
        self.generation.shutdown(wait=False, cancel_futures=True)
        self.retrieval.shutdown(wait=False, cancel_futures=True)
        self.routing.shutdown(wait=False, cancel_futures=True)


def public_terminal_result(reason):
    if reason == "LIVE_REVIEW_REQUIRED":
        return {"state": "REVIEW_REQUIRED", "outcome": None, "claims": [],
                "failure": "NO_USABLE_RESPONSE"}
    failure = {
        "LIVE_TIMEOUT": "TIMEOUT",
        "LIVE_QUEUE_TIMEOUT": "TIMEOUT",
        "LIVE_PROVIDER_ERROR": "PROVIDER_UNAVAILABLE",
        "PLAN_QUOTA_EXCEEDED": "PLAN_QUOTA_EXCEEDED",
    }.get(reason, "TECHNICAL_ERROR")
    return {"state": "UNKNOWN", "outcome": None, "claims": [], "failure": failure}


def public_result(result):
    """Project producer-checked quotes only. Keep raw provider data private."""
    if not isinstance(result, dict) or not isinstance(result.get("issues"), list):
        raise DispatchClaimDenied()
    if result["issues"]:
        return ArvanLiveDispatch._result("REVIEW_REQUIRED")
    outcome, claims = result["outcome"], result["claims"]
    if not isinstance(claims, list):
        raise DispatchClaimDenied()
    if outcome == "NO_ANSWER" and not claims:
        return {"state": "READY", "outcome": outcome, "claims": []}
    if outcome != "ANSWER" or not 1 <= len(claims) <= MAX_ANSWER_CLAIMS:
        raise DispatchClaimDenied()
    safe = []
    for claim in claims:
        citation = claim["citation"]
        try:
            text = staging_display_text(claim["text"])
        except ValueError:
            raise DispatchClaimDenied() from None
        quote, chunk = citation["quote"], citation["chunk_id"]
        if not isinstance(quote, str) or not quote.strip() or len(quote) > 2000:
            raise DispatchClaimDenied()
        if has_reasoning_markup(quote):
            raise DispatchClaimDenied()
        if not isinstance(chunk, str) or not chunk.strip() or len(chunk) > 256:
            raise DispatchClaimDenied()
        projected_claim = {"text": text, "quote": quote, "chunk_id": chunk}
        if chunk.startswith("enrichment:"):
            provenance = citation_metadata(citation.get("provenance"), chunk)
            if provenance is None:
                raise DispatchClaimDenied()
            projected_claim["provenance"] = provenance
        safe.append(projected_claim)
    projected = {"state": "READY", "outcome": outcome, "claims": safe}
    if "answer_markdown" in result:
        markdown = result["answer_markdown"]
        if (not isinstance(markdown, str) or not 1 <= len(markdown.strip()) <= MAX_ANSWER_MARKDOWN
                or has_reasoning_markup(markdown)):
            raise DispatchClaimDenied()
        markdown, _ = split_answer_artifacts(markdown, {c["chunk_id"] for c in safe})
        if not has_main_answer(markdown):
            raise DispatchClaimDenied()
        projected["answer_markdown"] = markdown
    return projected
