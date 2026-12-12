"""Validate the portable assessment definition before writing a version."""

import re


RENDERERS = ("radar_24", "radar_6", "ladder_5", "allocation_band", "standard_likert")
CODE = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")
ID = re.compile(r"[A-Za-z0-9_-]{1,48}")
PLACEHOLDER = re.compile(r"\b(?:placeholder|todo|tbd|lorem ipsum)\b|(?:متن|سؤال|گزینه)\s+نمونه|\{\{[^}]+\}\}", re.I)


def _persian(value, limit):
    return (
        isinstance(value, str) and len(value) <= limit
        and bool(re.search(r"[آ-ی]", value)) and not PLACEHOLDER.search(value)
        and "\x00" not in value
    )


def validate_pack(pack, *, publishing=False):
    """Raise ValueError with the first actionable validation error."""
    if not isinstance(pack, dict):
        raise ValueError("ساختار بسته باید یک شیء JSON باشد.")
    code, renderer = pack.get("pack_code"), pack.get("renderer_type")
    if not isinstance(code, str) or not CODE.fullmatch(code) or renderer not in RENDERERS:
        raise ValueError("شناسه یا نوع نمایش بسته معتبر نیست.")
    if not _persian(pack.get("title"), 200):
        raise ValueError("عنوان فارسی معتبر وارد کنید.")
    description = pack.get("description", "")
    if not isinstance(description, str) or description and not _persian(description, 2000):
        raise ValueError("توضیحات باید فارسی و بدون متن نمونه باشد.")
    if (type(pack.get("is_primary", False)) is not bool
            or type(pack.get("sort_order", 100)) is not int
            or not -10000 <= pack.get("sort_order", 100) <= 10000
            or not isinstance(pack.get("source_reference", {}), dict)):
        raise ValueError("ترتیب، اولویت یا مرجع بسته معتبر نیست.")
    questions, config = pack.get("questions_json"), pack.get("scoring_config_json", {})
    if not isinstance(questions, list) or not 1 <= len(questions) <= 100 or not isinstance(config, dict):
        raise ValueError("سؤالات یا تنظیمات امتیازدهی معتبر نیست.")

    expected = {"radar_24": 24, "radar_6": 6, "ladder_5": 1}.get(renderer)
    if expected and len(questions) != expected:
        raise ValueError(f"این نمایشگر به {expected} سؤال نیاز دارد.")

    ids = set()
    for question in questions:
        if not isinstance(question, dict):
            raise ValueError("ساختار سؤال معتبر نیست.")
        key = question.get("id")
        if not isinstance(key, str) or not ID.fullmatch(key) or key in ids or key == "_note":
            raise ValueError("شناسهٔ سؤال نامعتبر یا تکراری است.")
        ids.add(key)
        if not _persian(question.get("text"), 800):
            raise ValueError(f"متن فارسی سؤال {key} معتبر نیست.")
        if renderer == "radar_24" and not _persian(question.get("group"), 100):
            raise ValueError(f"سرفصل سؤال {key} معتبر نیست.")
        if renderer == "radar_6":
            if question.get("choices"):
                raise ValueError("مقیاس نمودار شش‌محوره از صفر تا صد با گام پنج است.")
            continue
        choices = question.get("choices", {})
        if not isinstance(choices, dict) or len(choices) > 20 or any(
            not isinstance(option, str) or not ID.fullmatch(option) or not _persian(label, 300) for option, label in choices.items()
        ):
            raise ValueError(f"گزینه‌های سؤال {key} معتبر نیستند.")
        if renderer in ("radar_24", "ladder_5") and set(choices) != set("12345"):
            raise ValueError(f"سؤال {key} باید مقیاس ۱ تا ۵ داشته باشد.")
        if renderer == "standard_likert" and (
            len(choices) < 2 or "weights" not in config and set(choices) != set("12345")
        ):
            raise ValueError(f"مقیاس سؤال {key} معتبر نیست.")
        if renderer == "allocation_band":
            points = question.get("points", {})
            if (not isinstance(points, dict) or set(points) != set(choices)
                    or any(type(point) is not int or not 0 <= point <= 100 for point in points.values())
                    or len(choices) < 2 and (publishing or choices)):
                raise ValueError(f"امتیاز گزینه‌های سؤال {key} معتبر نیست.")

    if renderer == "radar_24" and len({question["group"] for question in questions}) != 6:
        raise ValueError("چرخ زندگی مالی به شش سرفصل نیاز دارد.")
    if renderer == "allocation_band":
        _validate_bands(config, questions, publishing)
    if renderer == "standard_likert" and {"weights", "choice_points", "points"} & config.keys():
        _validate_weights(config, questions, ids)


def _validate_weights(config, questions, ids):
    weights, points = config.get("weights"), config.get("choice_points")
    if not isinstance(weights, dict) or set(weights) != ids or (
        points is not None and (not isinstance(points, dict) or set(points) != ids)
    ):
        raise ValueError("وزن و امتیاز همهٔ سؤالات الزامی است.")
    options = {question["id"]: set(question["choices"]) for question in questions}
    for key in ids:
        values = points[key] if points is not None else config.get("points")
        if (type(weights[key]) is not int or not 1 <= weights[key] <= 100
                or not isinstance(values, dict) or set(values) != options[key]
                or any(type(value) is not int or not 0 <= value <= 100 for value in values.values())
                or max(values.values()) == 0):
            raise ValueError(f"وزن یا امتیاز گزینه‌های سؤال {key} معتبر نیست.")
    yellow, green = config.get("yellow_score"), config.get("green_score")
    if type(yellow) is not int or type(green) is not int or not 0 <= yellow <= green <= 100:
        raise ValueError("آستانه‌های نمرهٔ آزمون معتبر نیستند.")
    if not {"blueprint", "observations"} & config.keys():
        return
    blueprint, observations = config.get("blueprint"), config.get("observations")
    if (points is None or not isinstance(blueprint, dict) or set(blueprint) != ids
            or any(not isinstance(item, dict) or not isinstance(item.get("dimension"), str)
                   or not ID.fullmatch(item["dimension"]) for item in blueprint.values())
            or not isinstance(observations, dict)):
        raise ValueError("تعریف ابعاد یا مشاهده‌های آزمون معتبر نیست.")
    for item in observations.values():
        key = item.get("question") if isinstance(item, dict) else None
        if (not isinstance(key, str) or key not in options or not isinstance(item.get("values"), dict)
                or set(item["values"]) != options[key]
                or any(type(value) not in (str, bool) for value in item["values"].values())):
            raise ValueError("مقادیر مشاهدهٔ آزمون معتبر نیستند.")


def _validate_bands(config, questions, publishing):
    bands, count = config.get("bands"), config.get("question_count")
    if (not isinstance(bands, list) or not 1 <= len(bands) <= 100
            or type(count) is not int or not len(questions) <= count <= 100
            or publishing and len(questions) != count):
        raise ValueError("برای انتشار، همهٔ سؤالات و بازه‌های امتیاز را وارد کنید.")
    end = None
    for band in bands:
        fields = ("min", "max", "equity", "fixed_income")
        if not isinstance(band, dict) or any(type(band.get(key)) is not int for key in fields):
            raise ValueError("مقادیر بازه باید عدد صحیح باشند.")
        low, high, equity, fixed_income = (band[key] for key in fields)
        if (not 0 <= low <= high <= 10000 or end is not None and low != end + 1
                or not 0 <= equity <= 100 or equity + fixed_income != 100):
            raise ValueError("بازه‌ها باید پیوسته، بدون هم‌پوشانی و با مجموع سهم ۱۰۰ باشند.")
        end = high
    complete = len(questions) == count and all(question.get("points") for question in questions)
    if complete:
        low = sum(min(question["points"].values()) for question in questions)
        high = sum(max(question["points"].values()) for question in questions)
        if (bands[0]["min"], bands[-1]["max"]) != (low, high):
            raise ValueError("بازه‌ها باید تمام دامنهٔ ممکن امتیاز را پوشش دهند.")
