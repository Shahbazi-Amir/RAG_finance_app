"""Literal first-person qualitative extraction for the shared turn decision."""

import re
from dataclasses import dataclass
from typing import Any

from src.phase4.calculators.chat_profile import _normalized_command
from src.phase4.profile.memory import FIELDS, normalize_patch
from src.phase4.calculators.currency import normalize_toman


@dataclass(frozen=True)
class QualitativeFact:
    field: str
    value: Any
    ownership: str
    horizon: str | None = None


_THIRD_PARTY = re.compile(r'(?<!\w)(?:دوستم|دوست من|برادرم|خواهرم|همکارم|پدرم|مادرم|همسرم|او|ایشان|شخص دیگری|فرد دیگری)(?!\w)')
_SELF = re.compile(r'(?<!\w)(?:من|هستم|دارم|ندارم|شغلم|دغدغه ام|هدفم|می خواهم|می خوام|میخواهم|میخوام|فریلنسرم|کارمندم|مستاجرم|مستأجرم|اجاره نشینم|متاهلم|متأهلم|مجردم|نگرانی ام)(?!\w)')
_NUMBERS = {'یک': 1, 'دو': 2, 'سه': 3, 'چهار': 4, 'پنج': 5, 'شش': 6, 'هفت': 7, 'هشت': 8, 'نه': 9, 'ده': 10}


def _text(value):
    return ' '.join(_normalized_command(value).translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')).replace('‌', ' ').split())


def _number(value):
    return int(value) if value.isascii() and value.isdigit() else _NUMBERS.get(value)


def _horizon(text):
    match = re.search(r'(\d+|یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده)\s*(روز|ماه|سال)', text)
    if match:
        count = _number(match[1])
        if count is not None:
            months = count * {'روز': 1 / 30, 'ماه': 1, 'سال': 12}[match[2]]
            return 'short' if months <= 1 else 'medium' if months <= 6 else 'long'
    for phrase, horizon in (('کوتاه مدت', 'short'), ('میان مدت', 'medium'), ('بلند مدت', 'long')):
        if phrase in text:
            return horizon
    return None


def is_nonliteral(question):
    from .router import is_hypothetical
    text = _text(question)
    return (is_hypothetical(question)
            or bool(re.search(r'(?<!\w)(?:مثلا|مثلاً|فرضا|فرضاً|تصور کن|به عنوان مثال)(?!\w)', text))
            or bool(_THIRD_PARTY.search(text) and re.search(r'(?<!\w)(?:گفت|می گوید|می گفت|نوشته)(?!\w)', text)))


def offline_facts(question):
    if is_nonliteral(question):
        return ()
    facts, goals = {}, []
    def add(field, value, horizon=None):
        fact = QualitativeFact(field, value, 'self', horizon)
        if field == 'goals_json':
            goals.append(fact)
        else:
            facts[field] = fact

    for part in re.split(r'[،؛.!؟?]|\s+و\s+', _text(question)):
        part = part.strip()
        if _THIRD_PARTY.search(part) or re.search(r'(?<!\w)(?:شاید|احتمالا|احتمالاً|آیا)(?!\w)', part):
            continue
        for phrase, value in ((r'فریلنسر(?:م| هستم)', 'freelancer'), (r'کارمند(?:م| هستم)', 'employee'),
                              (r'کسب و کار خودم را دارم', 'business'), (r'درآمد ترکیبی دارم', 'mixed')):
            match = re.search(phrase, part)
            if match:
                add('income_stability', value)
                occupation = part[:match.start()].removeprefix('من ').strip()
                if occupation and len(occupation) <= 80 and '؟' not in occupation:
                    add('occupation', occupation)
        match = re.fullmatch(r'(?:من )?(?:شغلم|حرفه ام) (.+?)(?: است| هست)?', part)
        if match:
            add('occupation', match[1])
        match = re.fullmatch(r'(?:من )?(برنامه نویس|معلم|پزشک|مهندس|طراح|فروشنده|پرستار)(?:م| هستم)', part)
        if match:
            add('occupation', match[1])
        for phrase, value in ((r'(?:مستاجر|مستأجر|اجاره نشین)(?:م| هستم)', 'renter'),
                              (r'مالک خانه(?: ام| هستم)', 'owner'), (r'با خانواده زندگی می کنم', 'with_family')):
            if re.search(phrase, part):
                add('housing_status', value)
        for phrase, value in ((r'مت[اأ]هل(?:م| هستم)', 'married'), (r'مجرد(?:م| هستم)', 'single')):
            if re.search(phrase, part):
                add('family_status', value)
        match = re.search(r'(\d+|یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده)\s*(?:تا\s*)?(?:بچه|فرزند|نفر تحت تکفل)\s*دارم', part)
        if match and _number(match[1]) is not None:
            add('dependents_count', _number(match[1]))
        match = re.fullmatch(r'(?:من )?(?:دغدغه ام|دغدغه مالی ام|دغدغه اصلی من|نگرانی ام) (.+)', part)
        if match:
            add('primary_concern', match[1])
        match = re.fullmatch(r'(?:من )?(?:محدودیت مالی من|محدودیت مالی ام|ترجیح مالی من|ترجیح می دهم) (.+)', part)
        if match:
            add('constraints_json', match[1])
        match = re.fullmatch(r'(?:من )?(?:هدفم|می خواهم|می خوام|میخوام|میخواهم) (.+)', part)
        if match:
            value = match[1]
            title = re.sub(r'^تا\s+(?:\d+|یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده)\s*(?:روز|ماه|سال)\s*(?:دیگه|دیگر|آینده)?\s*', '', value).strip()
            if title and not re.search(r'(?:بدونم|بدانم|بپرسم|توضیح|بهم بگی|بگویی|بهم بگو|راهکار بدی|راهنمایی کنی)', title):
                amount = re.search(r'\s+(?:به مبلغ|با بودجه)\s+(.+?(?:تومان|ریال))$', title)
                if amount:
                    try:
                        normalize_toman(amount[1])
                        title = {'title': title[:amount.start()].strip(), 'target_amount_toman': amount[1]}
                    except ValueError:
                        pass
                add('goals_json', title, _horizon(value))
    return (*facts.values(), *goals)


def parse_facts(doc, question):
    """Accept only typed claims with literal first-person evidence in the current turn."""
    raw = doc.get('qualitative_facts', [])
    if not isinstance(raw, list) or len(raw) > 30:
        raise ValueError('Invalid qualitative facts')
    if question is None or is_nonliteral(question):
        return ()
    conservative = offline_facts(question)
    parts = [part for part in re.split(r'[،؛.!؟?]|\s+و\s+', _text(question))
             if _SELF.search(part) and not _THIRD_PARTY.search(part)
             and not re.search(r'(?<!\w)(?:شاید|احتمالا|احتمالاً|آیا)(?!\w)', part)]
    result = []
    for item in raw:
        if (not isinstance(item, dict) or not {'field', 'value', 'ownership'} <= item.keys()
                or item.keys() - {'field', 'value', 'ownership', 'horizon'}):
            raise ValueError('Invalid qualitative fact')
        fact = QualitativeFact(**item)
        if fact.field not in FIELDS or fact.ownership not in ('self', 'hypothetical', 'third_party') or fact.horizon not in (None, 'short', 'medium', 'long'):
            raise ValueError('Invalid qualitative fact')
        if fact.ownership != 'self':
            continue
        if fact in conservative:
            result.append(fact)
            continue
        if fact.field == 'goals_json':
            value = fact.value if isinstance(fact.value, dict) else {'title': fact.value}
            # A goal amount is stored only when it is a literal string from this turn.
            if set(value) - {'title', 'target_amount_toman', 'horizon'} or not isinstance(value.get('title'), str):
                continue
            amount = value.get('target_amount_toman')
            matching = next((part for part in parts if _text(value['title']) in part and
                             (amount is None or isinstance(amount, str) and _text(amount) in part)), None)
            if matching is None:
                continue
            horizon = _horizon(matching)
            value = {**value, 'horizon': horizon}
            patch = {'goals_json': [value]}
            fact = QualitativeFact(fact.field, value, 'self', horizon)
        elif isinstance(fact.value, str) and any(_text(fact.value) in part for part in parts):
            patch = {fact.field: [fact.value] if fact.field == 'constraints_json' else fact.value}
        else:
            continue
        try:
            normalize_patch(patch)
        except ValueError:
            continue
        result.append(fact)
    return tuple(result)
