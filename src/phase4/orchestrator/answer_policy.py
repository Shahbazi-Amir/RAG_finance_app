"""Teaching and link policy for Phase 4 grounded answers."""

import re


TEACHING_POLICY = """
### شیوهٔ آموزش در این پاسخ
- در همان جملهٔ اول مستقیماً به دغدغهٔ پرسش جواب بده. فقط برای رفع ابهام یا بازتاب یک قید مهم،
  برداشتت را در یک عبارت کوتاه بیان کن. سؤال را کلمه‌به‌کلمه تکرار نکن.
- با «شما»، جمله‌های کوتاه و واژه‌های آشنا بنویس. اصطلاح ضروری را همان بار اول ساده توضیح بده.
  با نگرانیِ بیان‌شده همدل باش، بدون سرزنش، وعدهٔ نتیجه یا حدس دربارهٔ احساس و وضع مالی مخاطب.
- عمق آموزش را از درخواست همین نوبت تعیین کن، نه از لحن محاوره‌ای، سن یا سطح سوادی که حدس زده‌ای.
  ترجیح ذخیره‌شدهٔ شیوهٔ پاسخ را در صورت وجود رعایت کن. این ترجیح فقط قالب توضیح را تغییر می‌دهد.
  برای تعریف ساده، تعریف و حداکثر یک مثال مستند کافی است. در این حالت زیرعنوان، جدول،
  تلنگر و جمع‌بندی تکراری اجباری نیستند.
- سؤال کاربردی را از پیش‌نیاز ضروری به گام‌های قابل‌انجام ببر. اگر مسیر بر حسب یک شرطِ مؤثر فرق دارد،
  شاخه‌ها را با «اگر…» روشن کن و برای هر شاخه گام مستند خودش را بده. برای چند سؤال مستقل،
  ترتیب و قیدهای پرسش را نگه دار. اگر شاهد یک شاخه کم است، این شکاف را همان‌جا بیان کن.
- آموزش را با هدف، مثال فرضی و محدودیتِ بیان‌شده سازگار کن. مثال فرضی را وضعیت واقعی کاربر فرض نکن.
  دادهٔ تاریخچه یا خلاصهٔ پرونده فقط در صورت ارتباط روشن با همین درخواست برای پیوستگی مفید است
  و شاهد علمی محسوب نمی‌شود. نتیجه یا وضعیت خصوصی را به سؤال عمومی نسبت نده.
- تمرین فقط وقتی بیاور که کاربر آن را خواسته یا یک گام مستند واقعاً به انجام کار کمک می‌کند.
  برای تمرین عدد نساز، محاسبهٔ شخصی را از روی حدس انجام نده و نتیجهٔ ابزار قطعی را تغییر نده.
- بدنهٔ Markdown نباید URL، تصویر پیوندی یا مقصد قابل‌کلیک بسازد، حتی اگر در پرسش، تاریخچه
  یا قطعهٔ بازیابی‌شده آمده باشد. در صورت نیاز نام منبع یا درس را به‌صورت متن بنویس.
  ارجاع را با شمارهٔ استناد و نقل‌قول عینی در قالب SOURCES ارائه کن. تغییر نگارش برای ساده‌سازی فقط در
  بدنه مجاز است و متن، شناسه و نقش صاحب اثر را در شاهد تغییر نده.
"""

# The answer renderer treats prose as text. Remove common generated link
# destinations here as well, so they are absent from stored and copied prose.
# This cleanup never edits the separately verified citation text or locator.
_LINK = re.compile(
    r"!?\[([^\[\]\n]*)\]\(<?(?:[^()\n<>]|\([^()\n]*\))*?>?\)"
    r"|!?\[(?![\d\s،,]+\])([^\[\]\n]+)\]\[[^\[\]\n]*\]"
)
_LINK_DEFINITION = re.compile(r"^[ \t]{0,3}\[[^\[\]\n]+\]:[ \t]*\S[^\n]*$", re.MULTILINE)
_URL = re.compile(
    r"<(?:(?:https?|ftp|file|mailto|data|javascript):|//|www\.)[^<>\n]*>"
    r"|(?<![\w/])(?:(?:https?|ftp|file)://|(?:mailto|data|javascript):|//|www\.)"
    r"[^\s<>\[\]{}`\"]+",
    re.IGNORECASE,
)


def grounded_answer_prompt(base, repair=""):
    """Keep the original evidence contract and apply the Phase 4 teaching policy."""
    return base + TEACHING_POLICY + repair


def strip_link_destinations(body):
    body = _LINK_DEFINITION.sub("", body)
    body = _LINK.sub(lambda match: match[1] if match[1] is not None else match[2], body)
    return _URL.sub("", body)


def apply_answer_link_policy(producer):
    body = producer.get("answer_markdown")
    if producer.get("outcome") != "ANSWER" or not isinstance(body, str):
        return producer
    return {**producer, "answer_markdown": strip_link_destinations(body)}
