"""Financial literacy curriculum, deterministic quiz scoring and owner-scoped certification."""

import os
import re
from unicodedata import category
from uuid import uuid4
from urllib.parse import urlsplit

from src.phase4.assessments.packs import published_packs
from src.phase4.calculators.health import monthly_surplus
from src.phase4.profile.service import latest_snapshot, memar_summary

# Every quiz places the correct option at the index held alongside the public choices.
_MODULES = (
    ("cash", "بودجه‌بندی و کنترل جریان نقد",
     "درآمد ماهانه را از هزینه‌ها و اقساط جدا ثبت کنید. اگر جریان نقد منفی است، ابتدا هزینه‌های اختیاری و سررسید تعهدها را مرور کنید.",
     "از ۲۰ میلیون تومان درآمد، پس از ۱۴ میلیون تومان هزینه و ۳ میلیون تومان قسط، ۳ میلیون تومان مازاد می‌ماند.",
     "assessment", "quick_15", (
         ("برای محاسبهٔ مازاد چه می‌کنید؟", ("کسر هزینه و قسط از درآمد", "جمع درآمد و قسط", "کسر فقط قسط"), 0),
         ("اولین اقدام در کسری تکرارشونده چیست؟", ("افزایش سقف خرید", "مرور هزینه‌های قابل کاهش", "نادیده گرفتن اقساط"), 1),
         ("قسط یک خرید را کجا ثبت می‌کنید؟", ("درآمد", "دارایی نقدی", "خروجی ماهانه"), 2),
     )),
    ("reserve", "صندوق اضطراری و تاب‌آوری مالی",
     "اندازهٔ صندوق را با چند ماه از هزینه‌های ضروری بسنجید. ذخیره را در محلی نقدشونده نگه دارید و پس از مصرف، برنامهٔ بازسازی داشته باشید.",
     "اگر هزینهٔ ضروری ماهانه ۱۰ میلیون تومان باشد، هدف سه‌ماههٔ صندوق ۳۰ میلیون تومان است.",
     "assessment", "quick_15", (
         ("هدف سه‌ماهه با هزینهٔ ضروری ماهانهٔ ۸ میلیون تومان چقدر است؟", ("۸ میلیون", "۱۶ میلیون", "۲۴ میلیون"), 2),
         ("ویژگی مهم ذخیرهٔ اضطراری چیست؟", ("دسترسی سریع", "نوسان بالا", "دورهٔ قفل طولانی"), 0),
         ("پس از برداشت برای یک حادثه، چه می‌کنید؟", ("صندوق را حذف می‌کنم", "برای بازسازی آن واریز منظم می‌گذارم", "برداشت را درآمد ثبت می‌کنم"), 1),
     )),
    ("debt", "مدیریت اعتبار و اولویت‌بندی بدهی‌ها",
     "مانده، هزینهٔ اعتبار و موعد هر بدهی را بنویسید. حداقل پرداخت‌ها را به‌موقع انجام دهید و هزینهٔ کل بازپرداخت را مقایسه کنید.",
     "برای دو وام ۱۰ میلیون تومانی با هزینهٔ مالی ۱ و ۲ میلیون تومان، وام دوم در شرایط برابر گران‌تر است.",
     "assessment", "quick_15", (
         ("برای مقایسهٔ دو وام هم‌مبلغ چه چیزی را می‌سنجید؟", ("نام بانک", "هزینهٔ کل بازپرداخت", "تعداد برگه‌ها"), 1),
         ("پیش از پرداخت اضافهٔ یک بدهی چه کاری اولویت دارد؟", ("پرداخت به‌موقع حداقل تعهد همهٔ بدهی‌ها", "گرفتن یک وام تازه", "حذف یادآور اقساط"), 0),
         ("کدام داده برای برنامهٔ بازپرداخت لازم است؟", ("رنگ کارت", "زمان خرید", "مانده، هزینه و سررسید"), 2),
     )),
    ("saving", "پس‌انداز هدفمند و اصول سرمایه‌گذاری",
     "برای هر هدف، مبلغ و موعد تعیین کنید. ابزار مالی را بر پایهٔ افق زمانی، ریسک و نقدشوندگی مقایسه کنید و به یک دارایی وابسته نشوید.",
     "برای هدف ۱۲ میلیون تومانی در شش ماه، بدون فرض بازده، باید ماهانه ۲ میلیون تومان کنار بگذارید.",
     "actions", "investment_charter", (
         ("برای هدف ۹ میلیون تومانی در سه ماه، بدون بازده، پس‌انداز ماهانه چقدر است؟", ("۳ میلیون", "۶ میلیون", "۹ میلیون"), 0),
         ("تنوع‌بخشی چه چیزی را کاهش می‌دهد؟", ("لزوم تعیین هدف", "وابستگی به یک دارایی", "نیاز به نقدشوندگی"), 1),
         ("برای پولی که ماه بعد لازم دارید، چه معیاری مهم‌تر است؟", ("بیشترین نوسان", "بیشترین تبلیغ", "نقدشوندگی و حفاظت از اصل پول"), 2),
     )),
    ("risk", "مدیریت ریسک و پوشش بیمه‌ای دارایی‌ها",
     "ریسک‌های پرهزینه و کم‌احتمال را اول بررسی کنید. سقف، استثنا و فرانشیز بیمه را بخوانید تا سهم پرداخت خودتان معلوم باشد.",
     "اگر زیان تحت پوشش ۲۰ میلیون تومان و فرانشیز ثابت ۲ میلیون تومان باشد، با فرض سقف کافی ۱۸ میلیون تومان قابل پرداخت است.",
     "actions", "risk_insurance_checklist", (
         ("فرانشیز چه معنایی دارد؟", ("سقف فروش", "بخشی از خسارت بر عهدهٔ بیمه‌گذار", "سود بیمه"), 1),
         ("با خسارت ۱۰ میلیون تومان و فرانشیز ۱ میلیون تومان، سقف کافی و پوشش معتبر، پرداخت چقدر است؟", ("۹ میلیون", "۱ میلیون", "۱۱ میلیون"), 0),
         ("در مقایسهٔ بیمه‌ها کدام را هم باید بخوانید؟", ("لوگو", "رنگ فاکتور", "استثناهای پوشش"), 2),
     )),
    ("choices", "تصمیم‌گیری مالی هوشمند و مهار خرید هیجانی",
     "نیاز را از خواسته جدا کنید، هزینهٔ فرصت را بسنجید و برای خرید غیرفوری زمان مکث بگذارید. تعمیر، اجاره و گزینه‌های کم‌هزینه را مقایسه کنید.",
     "اگر تعمیر وسیلهٔ فعلی ۵۰۰ هزار تومان و خرید جایگزین ۳ میلیون تومان باشد، تعمیرِ کافی ۲٫۵ میلیون تومان از بودجه را آزاد می‌گذارد.",
     "actions", "purchase_filter", (
         ("برای خرید غیرفوری چه کاری مناسب است؟", ("خرید در اولین فرصت", "نادیده گرفتن گزینه‌ها", "مکث و مقایسه با جایگزین"), 2),
         ("هزینهٔ فرصت چیست؟", ("ارزش بهترین گزینه‌ای که کنار می‌گذارید", "فقط هزینهٔ ارسال", "مالیات فروش"), 0),
         ("تعمیر ۱ میلیون تومان و خرید ۴ میلیون تومان است. اگر تعمیر کافی باشد چه مبلغی آزاد می‌ماند؟", ("۱ میلیون", "۳ میلیون", "۵ میلیون"), 1),
     )),
)
_MODULE_BY_CODE = {module[0]: module for module in _MODULES}
_MAIN = {"quick_15", "memar_wheel_24"}
_PASS = 2
_AXIS = {
    "budgeting": "cash", "خرج و پس‌انداز": "cash", "بودجه‌بندی": "cash",
    "emergency": "reserve", "صندوق اضطراری": "reserve",
    "debt": "debt", "اعتبار و بدهی": "debt", "مدیریت بدهی": "debt",
    "goal_saving": "saving", "inflation": "saving", "سرمایه‌گذاری": "saving",
    "مدیریت ریسک و بیمه": "risk", "تصمیمات مالی": "choices", "کاریابی و درآمد": "cash",
}
_CERTIFICATE = "code, recipient, issued_at, score"


class NotEligible(Exception):
    pass


def _assessment(conn, owner):
    return conn.execute(
        """SELECT a.computed_result_json AS result FROM coach_l1.assessment_attempts a
           JOIN coach_l1.assessment_versions v ON v.id=a.version_id
           WHERE a.user_id=%s AND a.status='submitted' AND v.pack_code = ANY(%s)
           ORDER BY a.submitted_at DESC, a.version_id DESC LIMIT 1""", (owner, sorted(_MAIN)),
    ).fetchone()


def _progress(conn, owner):
    return {row["module_code"]: row["best_correct"] for row in conn.execute(
        "SELECT module_code,best_correct FROM coach_l1.lesson_progress WHERE owner_id=%s", (owner,),
    ).fetchall()}


def _certificate(conn, owner):
    return conn.execute(f"SELECT {_CERTIFICATE} FROM coach_l1.learning_certificates WHERE owner_id=%s", (owner,)).fetchone()


def recommendation(snapshot, funds, assessment, done, *, preferred=()):
    candidates = list(preferred)
    if snapshot and monthly_surplus(snapshot["monthly_income_toman"], snapshot["monthly_expenses_toman"],
                                    snapshot["monthly_installments_toman"]) < 0:
        candidates.append(("cash", "برای جبران کسری جریان نقد"))
    if funds and int(funds["emergency_target"]) > 0 and not funds["is_emergency_complete"]:
        candidates.append(("reserve", "برای تکمیل پوشش صندوق اضطراری"))
    if assessment:
        domains = [(entry["label"], entry["score"]) for entry in assessment.get("domains", [])]
        dimensions = assessment.get("dimension_scores", {})
        axes = sorted(domains or dimensions.items(), key=lambda entry: entry[1])
        candidates.extend((_AXIS[axis], f"برای تمرین محور «{axis if axis in dict(domains) else _AXIS_LABEL.get(axis, axis)}»")
                          for axis, _ in axes if axis in _AXIS)
    candidates.extend((code, "درس بعدی در مسیر آموزش") for code in _MODULE_BY_CODE)
    match = next(((code, reason) for code, reason in candidates if code not in done), None)
    return {"code": match[0], "reason": match[1]} if match else None


_AXIS_LABEL = {"budgeting": "بودجه‌بندی", "emergency": "صندوق اضطراری", "debt": "مدیریت بدهی",
               "goal_saving": "پس‌انداز هدفمند", "inflation": "تورم"}


def _video(code):
    value = os.getenv("PHASE4_LEARNING_VIDEO_" + code.upper(), "").strip()
    try:
        url = urlsplit(value)
        if url.scheme == "https" and url.netloc in {"www.aparat.com", "aparat.com"} and value:
            return value
    except ValueError:
        pass
    return None


def learning_dashboard(conn, owner):
    progress = _progress(conn, owner)
    done = {code for code, score in progress.items() if score >= _PASS}
    assessment = _assessment(conn, owner)
    snapshot = latest_snapshot(conn, owner)
    summary = memar_summary(conn, owner)["summary"] if snapshot else None
    published = {pack["pack_code"] for pack in published_packs(conn, owner)}
    modules = []
    for code, title, lesson, example, tab, target, quiz in _MODULES:
        modules.append(dict(code=code, title=title, lesson=lesson, example=example, video_url=_video(code),
                            related={"section": tab, "code": target} if tab == "actions" or target in published else None,
                            questions=[{"text": text, "choices": choices} for text, choices, _ in quiz],
                            best_correct=progress.get(code), completed=code in done))
    return dict(modules=modules, total=len(_MODULES), completed=len(done), pass_correct=_PASS,
                assessment_completed=assessment is not None, eligible=len(done) == len(_MODULES) and assessment is not None,
                recommendation=recommendation(snapshot, summary["three_funds"] if summary else None,
                                              assessment["result"] if assessment else None, done),
                certificate=_certificate(conn, owner))


def submit_quiz(conn, owner, payload):
    if not isinstance(payload, dict) or set(payload) != {"module", "answers"}:
        raise ValueError()
    code, answers = payload["module"], payload["answers"]
    if not isinstance(code, str) or code not in _MODULE_BY_CODE:
        raise ValueError()
    quiz = _MODULE_BY_CODE[code][-1]
    if not isinstance(answers, list) or len(answers) != len(quiz) or any(
        type(answer) is not int or not 0 <= answer < len(question[1])
        for answer, question in zip(answers, quiz)
    ):
        raise ValueError()
    correct = sum(answer == question[2] for answer, question in zip(answers, quiz, strict=True))
    conn.execute(
        """INSERT INTO coach_l1.lesson_progress (owner_id,module_code,best_correct) VALUES (%s,%s,%s)
           ON CONFLICT (owner_id,module_code) DO UPDATE
           SET best_correct=greatest(lesson_progress.best_correct,excluded.best_correct)""", (owner, code, correct),
    )
    return {"correct": correct, "dashboard": learning_dashboard(conn, owner)}


def certificate_name(value):
    if not isinstance(value, str):
        raise ValueError()
    name = " ".join(value.strip().split())
    if not 2 <= len(name) <= 100 or any(category(char) in {"Cc", "Cs"} or
                                        category(char) == "Cf" and char != "\u200c" for char in name):
        raise ValueError()
    return name


def issue_certificate(conn, owner, payload):
    if not isinstance(payload, dict) or set(payload) != {"name"}:
        raise ValueError()
    name = certificate_name(payload["name"])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,27))", (owner,))
    existing = _certificate(conn, owner)
    if existing:
        return existing
    progress = _progress(conn, owner)
    if len(progress) != len(_MODULES) or min(progress.values()) < _PASS or not _assessment(conn, owner):
        raise NotEligible()
    return conn.execute(
        f"""INSERT INTO coach_l1.learning_certificates (owner_id,code,recipient,score)
            VALUES (%s,%s,%s,%s) RETURNING {_CERTIFICATE}""",
        (owner, "FIN-" + uuid4().hex.upper(), name, round(100 * sum(progress.values()) / (3 * len(_MODULES)))),
    ).fetchone()


def verify_certificate(conn, payload):
    if not isinstance(payload, dict) or set(payload) != {"code"} or not isinstance(payload["code"], str):
        raise ValueError()
    code = payload["code"].strip().upper()
    if not re.fullmatch(r"FIN-[A-F0-9]{32}", code):
        raise ValueError()
    legacy = conn.execute("SELECT * FROM coach_l1.verify_learning_certificate(%s)", (code,)).fetchone()
    return legacy or conn.execute("SELECT * FROM coach_l1.verify_course_certificate(%s)", (code,)).fetchone()
