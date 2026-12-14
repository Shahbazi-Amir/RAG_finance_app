"""Version-one course catalog and owner-scoped learning operations."""

import os
from urllib.parse import urlsplit
from uuid import uuid4

from src.phase4.assessments.learning import (
    _MODULE_BY_CODE, _assessment, _certificate, _progress, _video, NotEligible, certificate_name,
)
from src.phase4.calculators.chat_profile import parse_profile_update, profile_payload, proposed_amounts
from src.phase4.calculators.health import monthly_surplus
from src.phase4.profile.service import latest_snapshot, memar_summary, save_snapshot


def chapter(code, title, lesson, guidance, example, first, second):
    return code, title, ((code, lesson, guidance, example, 9),), (first, second)


def question(text, choices, correct):
    return text, choices, correct


def existing(code):
    identifier, title, lesson, example, _, _, quiz = _MODULE_BY_CODE[code]
    return (identifier, title, lesson, example, 9), quiz


cash, cash_quiz = existing("cash")
reserve, reserve_quiz = existing("reserve")
debt, debt_quiz = existing("debt")
saving, saving_quiz = existing("saving")
risk, risk_quiz = existing("risk")
choices, choices_quiz = existing("choices")

FINANCIAL = (
    chapter("foundations", "اهمیت سواد مالی", "از هدف تا تصمیم",
            "ابتدا یک هدف مالی قابل‌سنجش تعیین کنید. صورت مسئله را با ثبت موجودی و تعهدهای واقعی شروع کنید و ماه آینده دوباره اندازه بگیرید.",
            "برای هدف ۶ میلیون تومان در سه ماه، هر ماه ۲ میلیون تومان لازم است.",
            question("یک هدف قابل اندازه‌گیری کدام است؟", ("مدیریت بهتر پول", "کنارگذاشتن ۶ میلیون تومان در سه ماه", "خرید ارزان‌تر"), 1),
            question("برای شروع، کدام داده را جمع می‌کنید؟", ("پیش‌بینی دوستان", "رنگ کارت", "موجودی و تعهدهای واقعی"), 2)),
    ("cash", "خرج و پس‌انداز", (cash, reserve), cash_quiz[:2] + reserve_quiz[:1]),
    ("debt", "مدیریت اعتبار و بدهی", (debt,), debt_quiz),
    chapter("income", "کاریابی و درآمد", "مقایسهٔ درآمد خالص",
            "برای مقایسهٔ فرصت شغلی، دریافتی پایدار را پس از هزینهٔ رفت‌وآمد و سایر هزینه‌های کار بسنجید. درآمد نامنظم را با میانگین چند ماه و سناریوی محافظه‌کارانه برآورد کنید.",
            "پیشنهاد ۲۴ میلیون تومان با ۲ میلیون تومان رفت‌وآمد، ۲۲ میلیون تومان پیش از سایر هزینه‌ها باقی می‌گذارد.",
            question("کدام معیار برای مقایسه بهتر است؟", ("درآمد پس از هزینه‌های کار", "فقط عنوان شغل", "فقط مبلغ ناخالص"), 0),
            question("برای درآمد نامنظم چه می‌کنید؟", ("بهترین ماه را مبنا می‌گیرم", "چند ماه را مرور می‌کنم", "همهٔ ماه‌ها را برابر فرض می‌کنم"), 1)),
    ("saving", "سرمایه‌گذاری", (saving,), saving_quiz),
    ("risk", "ریسک و بیمه", (risk,), risk_quiz),
    ("choices", "تصمیم‌گیری مالی", (choices,), choices_quiz),
    chapter("review", "جمع‌بندی", "مرور مالی ماهانه",
            "جریان نقد، بدهی و صندوق اضطراری را کنار هم مرور کنید. برای ماه بعد فقط یک اقدام با موعد و مبلغ روشن انتخاب کنید و اثر آن را ثبت کنید.",
            "کاهش ۵۰۰ هزار تومان از خرج ماهانه در سه ماه، ۱٫۵ میلیون تومان برای هدف آزاد می‌کند.",
            question("کدام اقدام برای ماه بعد قابل سنجش است؟", ("کمتر خرج کنم", "اقتصادی باشم", "۵۰۰ هزار تومان از هزینهٔ قابل حذف کم کنم"), 2),
            question("چه زمانی اثر اقدام را مرور می‌کنید؟", ("پایان ماه با دادهٔ واقعی", "وقتی همهٔ اهداف تمام شوند", "در اولین خرید"), 0)),
)

COACHING = (
    chapter("agreement", "قرارداد و اخلاق مربیگری", "توافق جلسه و محرمانگی",
            "در آغاز جلسه روی هدف و حدود محرمانگی توافق کنید. پیش از ورود به اعداد، اجازه بگیرید و تصمیم نهایی را به صاحب پرونده بسپارید.",
            "برای مرور بدهی ۱۲ میلیون تومان، ابتدا بپرسید کاربر مایل است مانده و سررسید را بررسی کند یا فقط هدف کلی را توضیح دهد.",
            question("پیش از پرسیدن ماندهٔ حساب چه می‌کنید؟", ("توافق و اجازه می‌گیرم", "عدد را حدس می‌زنم", "اطلاعات را منتشر می‌کنم"), 0),
            question("تصمیم نهایی با کیست؟", ("مربی", "کاربر", "کارفرما"), 1)),
    chapter("listening", "شنیدن و پرسش‌گری", "پرسش باز و بازتاب",
            "با پرسش باز شروع کنید. منظور کاربر را در یک جمله بازتاب دهید و برداشتتان را با خود او بررسی کنید.",
            "به‌جای سرزنش برای خرج ۲ میلیون تومان، بپرسید این خرید چه نیازی را پوشش داد و چه انتخاب دیگری ممکن بود.",
            question("کدام پرسش باز است؟", ("خرج زیاد بود؟", "این خرید چه نیازی را پوشش داد؟", "پشیمان هستید؟"), 1),
            question("بعد از بازتاب چه می‌کنید؟", ("برداشت را با کاربر تطبیق می‌دهم", "مکالمه را می‌بندم", "نسخهٔ واحد می‌دهم"), 0)),
    chapter("diagnosis", "تشخیص شکاف مالی", "خواندن شواهد پرونده",
            "دادهٔ ثبت‌شده و فرض کاربر را جدا کنید. ابتدا محدودیت فوری را پیدا کنید و درستی اعداد را با سؤال روشن بسنجید.",
            "با درآمد ۱۸ میلیون تومان و خروجی ۲۰ میلیون تومان، شکاف نقدی ۲ میلیون تومان است.",
            question("در این مثال شکاف چقدر است؟", ("۲۰ میلیون", "۱۸ میلیون", "۲ میلیون"), 2),
            question("دربارهٔ عدد حدسی چه می‌کنید؟", ("به‌عنوان فرض علامت می‌زنم", "آن را ثبت قطعی می‌کنم", "به سازمان می‌فرستم"), 0)),
    chapter("practice", "طراحی تمرین و پیگیری", "ساخت اقدام کوچک",
            "اقدام را با کاربر کوچک و زمان‌دار کنید. یک معیار قابل مشاهده تعیین کنید و در جلسهٔ بعد فقط نتیجهٔ همان آزمایش را بررسی کنید.",
            "برای ذخیرهٔ ۴ میلیون تومان در ۸ هفته، یک اقدام اولیه ثبت انتقال هفتهٔ اول به مبلغ ۵۰۰ هزار تومان است.",
            question("کدام اقدام روشن است؟", ("هفتهٔ اول ۵۰۰ هزار تومان منتقل کنم", "خودم را اصلاح کنم", "همهٔ بدهی را یکجا بپردازم"), 0),
            question("در پیگیری چه می‌سنجید؟", ("قضاوت کلی", "نتیجهٔ ثبت‌شدهٔ همان اقدام", "نظر دیگران"), 1)),
    chapter("review", "بازخورد و ارجاع", "پایان جلسه و مرز ارجاع",
            "بازخورد را بر رفتار قابل مشاهده بنا کنید. موضوعی که خارج از صلاحیت است با رضایت کاربر به متخصص مناسب ارجاع داده می‌شود.",
            "اگر کاربر دربارهٔ قرارداد بدهی ۸۰ میلیون تومان مسئلهٔ حقوقی دارد، جزئیات را با رضایت او برای بررسی تخصصی آماده کنید.",
            question("برای موضوع خارج از صلاحیت چه می‌کنید؟", ("حکم قطعی می‌دهم", "موضوع را حذف می‌کنم", "با رضایت کاربر ارجاع می‌دهم"), 2),
            question("بازخورد خوب به چه اشاره می‌کند؟", ("رفتار قابل مشاهده", "شخصیت فرد", "حدس مربی"), 0)),
)

CATALOG = {
    "financial": ("سواد مالی", "ابزارهای عملی برای بودجه، اعتبار، ذخیره و تصمیم مالی روزمره.", FINANCIAL),
    "coaching": ("تربیت مربی", "تمرین گفت‌وگو، تحلیل شکاف و پیگیری اقدام در مربیگری مالی.", COACHING),
}


def _certificate_for(conn, owner, course):
    return conn.execute(
        """SELECT code,recipient,issued_at,score FROM coach_l1.course_certificates
           WHERE owner_id=%s AND course_code=%s""", (owner, course),
    ).fetchone() or (_certificate(conn, owner) if course == "financial" else None)


def _quiz_for(chapters, item):
    if item == "pretest":
        return tuple(chapter[-1][0] for chapter in chapters[:3])
    return next((chapter[-1] for chapter in chapters if "quiz-" + chapter[0] == item), None)


def _course_video(key):
    source = os.getenv("PHASE4_LEARNING_VIDEO_" + key.upper(), "").strip()
    try:
        url = urlsplit(source)
        if (url.scheme == "https" and url.hostname and not url.username and not url.password
                and url.path.lower().endswith((".mp4", ".webm", ".ogg"))):
            return source
    except ValueError:
        pass
    return _video(key)


def course_catalog(conn, owner):
    rows = conn.execute("SELECT course_code,item_code,score FROM coach_l1.course_progress WHERE owner_id=%s", (owner,)).fetchall()
    scores = {(row["course_code"], row["item_code"]): row["score"] for row in rows}
    previous = _progress(conn, owner)
    courses = []
    for code, (title, description, chapters) in CATALOG.items():
        pretest_score = scores.get((code, "pretest"))
        required, public = [pretest_score is not None], []
        for chapter_code, chapter_title, lessons, quiz in chapters:
            items = []
            for lesson_code, label, summary, example, duration in lessons:
                item = "lesson-" + lesson_code
                done = (code, item) in scores or code == "financial" and previous.get(lesson_code, 0) >= 2
                required.append(done)
                items.append(dict(code=lesson_code, title=label, summary=summary, example=example, minutes=duration,
                                  video_url=_course_video(lesson_code if code == "financial" else code+"_"+lesson_code),
                                  completed=done))
            key = "quiz-" + chapter_code
            score = scores.get((code, key))
            if code == "financial" and score is None and all(previous.get(lesson[0], 0) >= 2 for lesson in lessons):
                score = min(round(previous[lesson[0]]*100/3) for lesson in lessons)
            required.append(score is not None and score >= 67)
            public.append(dict(code=chapter_code, title=chapter_title, lessons=items,
                               quiz=_public_quiz(key, quiz, score)))
        completed = sum(required)
        assessment = code != "financial" or bool(_assessment(conn, owner))
        courses.append(dict(code=code, title=title, description=description, instructor=os.getenv("PHASE4_LEARNING_INSTRUCTOR_"+code.upper()) or "هنوز معرفی نشده",
                            video_url=_course_video(code+"_intro"), minutes=sum(lesson[4] for chapter in chapters for lesson in chapter[2]),
                            chapters=public, pretest=_public_quiz("pretest", _quiz_for(chapters, "pretest"), pretest_score),
                            progress=round(100*completed/len(required)), completed=completed, total=len(required),
                            assessment_completed=assessment, eligible=all(required) and assessment,
                            certificate=_certificate_for(conn, owner, code)))
    return courses


def _public_quiz(code, quiz, score):
    return dict(code=code, score=score, questions=[dict(text=text, choices=choices) for text, choices, _ in quiz])


def record_course(conn, owner, payload):
    if not isinstance(payload, dict) or set(payload) not in ({"course", "item"}, {"course", "item", "answers"}):
        raise ValueError()
    course, item = payload["course"], payload["item"]
    if not isinstance(course, str) or course not in CATALOG or not isinstance(item, str):
        raise ValueError()
    chapters = CATALOG[course][-1]
    if "answers" in payload:
        quiz = _quiz_for(chapters, item)
        answers = payload["answers"]
        if not quiz or not isinstance(answers, list) or len(answers) != len(quiz) or any(
            type(answer) is not int or not 0 <= answer < len(entry[1]) for answer, entry in zip(answers, quiz)
        ):
            raise ValueError()
        score = round(100*sum(answer == entry[2] for answer, entry in zip(answers, quiz))/len(quiz))
    else:
        if item not in {"lesson-"+lesson[0] for chapter in chapters for lesson in chapter[2]}:
            raise ValueError()
        score = 100
    conn.execute(
        """INSERT INTO coach_l1.course_progress (owner_id,course_code,item_code,score) VALUES (%s,%s,%s,%s)
           ON CONFLICT (owner_id,course_code,item_code) DO UPDATE SET score=greatest(course_progress.score,excluded.score)""",
        (owner, course, item, score),
    )
    return {"score": score, "courses": course_catalog(conn, owner)}


def issue_course(conn, owner, payload):
    code = payload.get("course")
    if set(payload) != {"course", "name"} or not isinstance(code, str) or code not in CATALOG:
        raise ValueError()
    name = certificate_name(payload["name"])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,28))", (owner,))
    course = next(course for course in course_catalog(conn, owner) if course["code"] == code)
    if course["certificate"]:
        return course["certificate"]
    if not course["eligible"]:
        raise NotEligible()
    scores = [chapter["quiz"]["score"] for chapter in course["chapters"]]
    return conn.execute(
        """INSERT INTO coach_l1.course_certificates (owner_id,course_code,code,recipient,score) VALUES (%s,%s,%s,%s,%s)
           RETURNING code,recipient,issued_at,score""",
        (owner, code, "FIN-"+uuid4().hex.upper(), name, round(sum(scores)/len(scores))),
    ).fetchone()


_TOPICS = (
    (("بده", "وام", "قسط", "اعتبار"), "debt"),
    (("صندوق", "اضطرار"), "reserve"),
    (("بیمه", "ریسک"), "risk"),
    (("سرمایه", "پس‌انداز", "پس انداز"), "saving"),
    (("خرید", "هزینه فرصت", "استفاده"), "choices"),
    (("درآمد", "شغل", "کاریابی"), "income"),
)


def coach_reference(question, target=None):
    if target:
        for code, (title, _, chapters) in CATALOG.items():
            for index, (chapter_code, chapter_title, lessons, _) in enumerate(chapters, 1):
                for lesson in lessons:
                    if target == [code, chapter_code, lesson[0]]:
                        return dict(course=code, course_title=title, chapter=chapter_code, chapter_title=chapter_title,
                                    chapter_number=index, lesson=lesson[0], lesson_title=lesson[1],
                                    lesson_number=lessons.index(lesson)+1, tip=lesson[2])
    text = question.replace("ي", "ی").replace("ك", "ک")
    code = "coaching" if "مربیگری" in text or "مربی‌گری" in text or "مربی مالی" in text or "تربیت مربی" in text else "financial"
    lesson_code = ("listening" if "پرسش" in text else "agreement") if code == "coaching" else next(
        (lesson for terms, lesson in _TOPICS if any(term in text for term in terms)), "cash")
    _, _, chapters = CATALOG[code]
    for chapter_code, _, lessons, _ in chapters:
        if any(lesson[0] == lesson_code for lesson in lessons):
            return coach_reference(question, [code, chapter_code, lesson_code])


def academy_reply(conn, owner, payload):
    from src.phase4.orchestrator.router import is_hypothetical

    if not isinstance(payload, dict) or not {"question", "connected"} <= payload.keys() <= {"question", "connected", "lesson", "confirm"}:
        raise ValueError()
    question, connected, target = payload["question"], payload["connected"], payload.get("lesson")
    if (not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000 or type(connected) is not bool
            or target is not None and (not isinstance(target, list) or len(target) != 3 or not all(isinstance(part, str) for part in target))):
        raise ValueError()
    connected = connected and not is_hypothetical(question)
    if "confirm" in payload:
        if not connected or type(payload["confirm"]) is not int:
            raise ValueError()
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,25))", (owner,))
    snapshot = latest_snapshot(conn, owner) if connected else None
    proposal = proposed_amounts(question, snapshot) if connected and snapshot and parse_profile_update(question) else {}
    if "monthly_installments" in proposal and memar_summary(conn, owner)["profile"]["debts_json"]:
        proposal = {}
    if "confirm" in payload:
        if not proposal or snapshot["id"] != payload["confirm"]:
            raise NotEligible()
        save_snapshot(conn, owner, profile_payload(snapshot, proposal))
        return {"saved": True}
    if proposal:
        return {"reply": "مبلغ پیشنهادی آماده است. برای ثبت، آن را بررسی و تأیید کنید.",
                "proposal": {"snapshot": snapshot["id"], "amounts": {key: str(value) for key, value in proposal.items()}}}
    if question.strip(" !؟?،.‌") in {"سلام", "ممنون", "سپاس"}:
        return {"reply": "درود. می‌توانیم دربارهٔ بودجه، بدهی، پس‌انداز یا یکی از درس‌ها گفت‌وگو کنیم."}
    reference = coach_reference(question, target)
    reply = reference["tip"]
    if snapshot and reference["course"] == "financial":
        if reference["lesson"] == "debt":
            reply += f' مجموع اقساط ثبت‌شدهٔ شما {snapshot["monthly_installments_toman"]:,} تومان در ماه است.'
        elif reference["lesson"] == "reserve":
            fund = memar_summary(conn, owner)["summary"]["three_funds"]
            gap = max(0, int(fund["emergency_target"])-int(fund["balances"]["emergency"]))
            reply += (f" فاصلهٔ صندوق شما تا هدف {gap:,} تومان است." if gap else " فاصلهٔ ثبت‌شده‌ای تا هدف صندوق دیده نمی‌شود.")
        else:
            surplus = monthly_surplus(*(snapshot[key+"_toman"] for key in ("monthly_income","monthly_expenses","monthly_installments")))
            reply += f" جریان نقد ثبت‌شدهٔ شما {'کسری' if surplus < 0 else 'مازاد'} {abs(surplus):,} تومان در ماه دارد."
    return {"reply": reply, "reference": reference}
