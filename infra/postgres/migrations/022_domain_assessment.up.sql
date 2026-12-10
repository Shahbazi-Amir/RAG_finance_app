BEGIN;

-- Keep the previously published version available for existing drafts and results.
ALTER TABLE coach_l1.assessment_versions NO FORCE ROW LEVEL SECURITY;
DO $$
DECLARE
    code CONSTANT text := $domain$financial-capability-fa-1$domain$;
    assessment_title CONSTANT text := $domain$سنجش سلامت و سواد مالی$domain$;
    questions CONSTANT jsonb := $domain$[
  {
    "id": "budget-log",
    "text": "برای پیدا کردن دلیل کسری بودجه، اولین کار کاربردی چیست؟",
    "choices": {
      "a": "ثبت خرج‌های واقعی و دسته‌بندی آن‌ها",
      "b": "حذف همهٔ خریدهای اختیاری پیش از ثبت",
      "c": "حدس‌زدن مجموع خریدها از روی حافظه"
    }
  },
  {
    "id": "budget-needs",
    "text": "اگر بودجه برای داروی ضروری و خرید تفریحی کافی نیست، چه انتخابی مناسب‌تر است؟",
    "choices": {
      "a": "تقسیم برابر پول بدون توجه به ضرورت",
      "b": "اولویت‌دادن به داروی ضروری و بررسی زمان خرید تفریحی",
      "c": "اول خرید تفریحی تا تخفیف از دست نرود"
    }
  },
  {
    "id": "budget-cashflow",
    "text": "در بیشتر سه ماه گذشته، دخل شما نسبت به مخارج ضروری و اقساط چگونه بوده است؟",
    "choices": {
      "a": "برای پوشش مخارج کسری داشتم",
      "b": "تقریباً سربه‌سر بوده است",
      "c": "پس از پرداخت مخارج، ماندهٔ مثبت داشته‌ام"
    }
  },
  {
    "id": "debt-map",
    "text": "در نقشهٔ بدهکاری برای مدیریت اقساط، کدام اطلاعات باید ثبت شود؟",
    "choices": {
      "a": "فقط جمع مبلغ قسط‌های ماه جاری",
      "b": "فقط نام وام‌دهنده و تاریخ دریافت",
      "c": "ماندهٔ بدهی، مبلغ قسط و سررسید هر تعهد"
    }
  },
  {
    "id": "debt-decision",
    "text": "پیش از تعهد قسط تازه، کدام بررسی احتمال فشار بودجه را کمتر می‌کند؟",
    "choices": {
      "a": "امکان پرداخت قسط از درآمد معمول پس از هزینه‌های ضروری",
      "b": "مقایسهٔ مبلغ وام با بیشترین دریافتی سال",
      "c": "تکیه بر درآمدی که هنوز قطعی نیست"
    }
  },
  {
    "id": "debt-rollover",
    "text": "در سه ماه گذشته برای پرداخت اقساط قبلی چند وقت یک‌بار به بدهی تازه نیاز داشتید؟",
    "choices": {
      "a": "بارها برای بازپرداخت بدهی دوباره قرض گرفتم",
      "b": "یک بار به بدهی تازه نیاز داشتم",
      "c": "برای بازپرداخت اقساط قبلی قرض تازه نگرفتم"
    }
  },
  {
    "id": "reserve-use",
    "text": "کدام مورد با هدف صندوق اضطراری سازگار است؟",
    "choices": {
      "a": "خرید برنامه‌ریزی‌شدهٔ وسیلهٔ تفریحی",
      "b": "هزینهٔ ضروری و پیش‌بینی‌نشدهٔ تعمیر دستگاه گرمایشی",
      "c": "هزینهٔ سفر برنامه‌ریزی‌شده"
    }
  },
  {
    "id": "reserve-months",
    "text": "اگر درآمد قطع شود، ذخیرهٔ نقدشوندهٔ اضطراری شما تقریباً چند ماه مخارج ضروری و اقساط را پوشش می‌دهد؟",
    "choices": {
      "a": "کمتر از یک ماه",
      "b": "دست‌کم یک ماه و کمتر از سه ماه",
      "c": "دست‌کم سه ماه"
    }
  },
  {
    "id": "reserve-balance",
    "text": "پس از استفاده از بخشی از صندوق اضطراری، چه اقدامی تناسب بیشتری دارد؟",
    "choices": {
      "a": "صندوق را به خرج روزمره اختصاص دهیم",
      "b": "تا رخداد بعدی هیچ برنامه‌ای نریزیم",
      "c": "در بودجه‌های بعدی بازسازی ذخیره را برنامه‌ریزی کنیم"
    }
  },
  {
    "id": "inflation-basket",
    "text": "اگر درآمد ثابت بماند و هزینهٔ همان سبد ضروری بالا برود، قدرت خرید چه تغییری می‌کند؟",
    "choices": {
      "a": "کمتر می‌شود",
      "b": "ثابت می‌ماند چون درآمد عددی تغییر نکرده",
      "c": "بیشتر می‌شود چون سبد گران‌تر شده"
    }
  },
  {
    "id": "inflation-real",
    "text": "اگر ماندهٔ اسمی پس‌انداز ده درصد و قیمت سبد هدف بیست درصد افزایش یابد، توان خرید آن سبد چگونه تغییر می‌کند؟",
    "choices": {
      "a": "ده درصد بهتر می‌شود",
      "b": "کاهش می‌یابد",
      "c": "عوض نمی‌شود چون هر دو افزایش دارند"
    }
  },
  {
    "id": "inflation-risk",
    "text": "برای مقایسهٔ راه‌های حفظ ارزش پس‌انداز، چه ملاک‌هایی لازم‌اند؟",
    "choices": {
      "a": "فقط بیشترین سود اسمی معرفی‌شده",
      "b": "فقط قیمت امروز دارایی",
      "c": "تغییر قدرت خرید همراه با ریسک، نقدشوندگی و افق هدف"
    }
  },
  {
    "id": "saving-smart",
    "text": "کدام هدف پس‌انداز پیگیری‌پذیرتر است؟",
    "choices": {
      "a": "مبلغ و زمان مشخص برای هزینهٔ دورهٔ آموزشی، با سهم ماهانه",
      "b": "هر وقت ممکن شد پول بیشتری جمع کنم",
      "c": "منتظر یک دریافتی اتفاقی بمانم"
    }
  },
  {
    "id": "saving-replan",
    "text": "اگر قیمت یک هدف بالا برود و پرداخت سهم ماهانه دشوار شود، چه بازبینی‌ای مناسب‌تر است؟",
    "choices": {
      "a": "بودجه را بدون تغییر ثبت کنیم",
      "b": "مبلغ، مهلت و سهم پس‌انداز را با توان پرداخت تازه هماهنگ کنیم",
      "c": "بی‌درنگ از ذخیره اضطراری برداریم"
    }
  },
  {
    "id": "saving-capacity",
    "text": "در سه ماه گذشته، چقدر توانستید برای هدفی مشخص بعد از تأمین نیازها و اقساط کنار بگذارید؟",
    "choices": {
      "a": "در هیچ ماه مبلغی کنار نگذاشتم",
      "b": "فقط در بعضی ماه‌ها مبلغی کنار گذاشتم",
      "c": "به‌طور منظم سهم هدف را کنار گذاشتم"
    }
  }
]$domain$::jsonb;
    scoring CONSTANT jsonb := $domain${
  "weights": {
    "budget-log": 1,
    "budget-needs": 1,
    "budget-cashflow": 1,
    "debt-map": 1,
    "debt-decision": 1,
    "debt-rollover": 1,
    "reserve-use": 1,
    "reserve-months": 1,
    "reserve-balance": 1,
    "inflation-basket": 1,
    "inflation-real": 1,
    "inflation-risk": 1,
    "saving-smart": 1,
    "saving-replan": 1,
    "saving-capacity": 1
  },
  "choice_points": {
    "budget-log": {
      "a": 2,
      "b": 0,
      "c": 0
    },
    "budget-needs": {
      "a": 0,
      "b": 2,
      "c": 0
    },
    "budget-cashflow": {
      "a": 0,
      "b": 1,
      "c": 2
    },
    "debt-map": {
      "a": 0,
      "b": 0,
      "c": 2
    },
    "debt-decision": {
      "a": 2,
      "b": 0,
      "c": 0
    },
    "debt-rollover": {
      "a": 0,
      "b": 1,
      "c": 2
    },
    "reserve-use": {
      "a": 0,
      "b": 2,
      "c": 0
    },
    "reserve-months": {
      "a": 0,
      "b": 1,
      "c": 2
    },
    "reserve-balance": {
      "a": 0,
      "b": 0,
      "c": 2
    },
    "inflation-basket": {
      "a": 2,
      "b": 0,
      "c": 0
    },
    "inflation-real": {
      "a": 0,
      "b": 2,
      "c": 0
    },
    "inflation-risk": {
      "a": 0,
      "b": 0,
      "c": 2
    },
    "saving-smart": {
      "a": 2,
      "b": 0,
      "c": 0
    },
    "saving-replan": {
      "a": 0,
      "b": 2,
      "c": 0
    },
    "saving-capacity": {
      "a": 0,
      "b": 1,
      "c": 2
    }
  },
  "blueprint": {
    "budget-log": {
      "dimension": "budgeting",
      "competency": "SSM-C01",
      "evidence": [
        "costs"
      ],
      "kind": "scenario",
      "rationale": "ثبت هزینه نقطهٔ شروع تشخیص محل کسری است."
    },
    "budget-needs": {
      "dimension": "budgeting",
      "competency": "FDM-C02",
      "evidence": [
        "needs"
      ],
      "kind": "scenario",
      "rationale": "ضرورت و زمان نیاز مبنای اولویت‌بندی خرج هستند."
    },
    "budget-cashflow": {
      "dimension": "budgeting",
      "competency": "SSM-C02",
      "evidence": [
        "budget"
      ],
      "kind": "self_report",
      "rationale": "برای مقایسه، درآمد دریافت‌شده و هزینهٔ واقعی همان دوره را مبنا قرار دهید."
    },
    "debt-map": {
      "dimension": "debt",
      "competency": "CDB-C02",
      "evidence": [
        "debt"
      ],
      "kind": "scenario",
      "rationale": "مانده و جریان پرداخت هر دو برای دیدن فشار بدهی لازم‌اند."
    },
    "debt-decision": {
      "dimension": "debt",
      "competency": "CDB-C01",
      "evidence": [
        "loans"
      ],
      "kind": "scenario",
      "rationale": "توان پرداخت بر جریان نقدی قابل اتکا استوار است."
    },
    "debt-rollover": {
      "dimension": "debt",
      "competency": "CDB-C03",
      "evidence": [
        "debt"
      ],
      "kind": "self_report",
      "rationale": "تکرار قرض برای بازپرداخت، علامتی برای بازبینی چرخهٔ بدهی است."
    },
    "reserve-use": {
      "dimension": "emergency",
      "competency": "SSM-C03",
      "evidence": [
        "reserve"
      ],
      "kind": "scenario",
      "rationale": "صندوق اضطراری برای شوک‌های ضروری و پیش‌بینی‌نشده است."
    },
    "reserve-months": {
      "dimension": "emergency",
      "competency": "SSM-C03",
      "evidence": [
        "emergency"
      ],
      "kind": "self_report",
      "rationale": "ماه پوشش با مقایسهٔ ذخیرهٔ در دسترس و تعهدات ضروری ماهانه سنجیده می‌شود."
    },
    "reserve-balance": {
      "dimension": "emergency",
      "competency": "SSM-C04",
      "evidence": [
        "reserve"
      ],
      "kind": "scenario",
      "rationale": "بازسازی تدریجی ذخیره، توان مواجهه با شوک بعدی را حفظ می‌کند."
    },
    "inflation-basket": {
      "dimension": "inflation",
      "competency": "FLF-C01",
      "evidence": [
        "inflation"
      ],
      "kind": "scenario",
      "rationale": "قدرت خرید به نسبت درآمد به قیمت‌ها وابسته است."
    },
    "inflation-real": {
      "dimension": "inflation",
      "competency": "INV-C01",
      "evidence": [
        "real-value"
      ],
      "kind": "scenario",
      "rationale": "رشد مانده از رشد قیمت هدف کمتر است."
    },
    "inflation-risk": {
      "dimension": "inflation",
      "competency": "INV-C03",
      "evidence": [
        "real-value"
      ],
      "kind": "scenario",
      "rationale": "حفظ ارزش پول باید در کنار ریسک، افق و دسترسی به منابع سنجیده شود."
    },
    "saving-smart": {
      "dimension": "goal_saving",
      "competency": "SSM-C03",
      "evidence": [
        "savings-goal"
      ],
      "kind": "scenario",
      "rationale": "هدف دارای مبلغ، مهلت و سهم دوره‌ای قابل بازبینی است."
    },
    "saving-replan": {
      "dimension": "goal_saving",
      "competency": "SSM-C04",
      "evidence": [
        "savings-goal"
      ],
      "kind": "scenario",
      "rationale": "بازبینی هدف و مهلت، تعهد پس‌انداز را با امکانات واقعی هماهنگ می‌کند."
    },
    "saving-capacity": {
      "dimension": "goal_saving",
      "competency": "SSM-C03",
      "evidence": [
        "savings-goal"
      ],
      "kind": "self_report",
      "rationale": "پایداری سهم هدف پس از تأمین تعهدات، نشانه‌ای از توان پیگیری هدف است."
    }
  },
  "green_score": 80,
  "yellow_score": 50,
  "provenance": {
    "question_author": "RAG_finance_app",
    "author_role": "adaptation",
    "scientific_review": "pending",
    "framework": "RAG_finance_questions_assessments_and_validation_framework_fa.md"
  },
  "observations": {
    "cashflow": {
      "question": "budget-cashflow",
      "values": {
        "a": "deficit",
        "b": "balanced",
        "c": "surplus"
      }
    },
    "rollover": {
      "question": "debt-rollover",
      "values": {
        "a": true,
        "b": true,
        "c": false
      }
    },
    "reserve_band": {
      "question": "reserve-months",
      "values": {
        "a": "under_one",
        "b": "one_to_three",
        "c": "three_plus"
      }
    },
    "goal_capacity": {
      "question": "saving-capacity",
      "values": {
        "a": false,
        "b": false,
        "c": true
      }
    }
  }
}$domain$::jsonb;
BEGIN
    INSERT INTO coach_l1.assessment_versions
        (version_code, title, questions_json, scoring_rules_json, is_active)
    VALUES (code, assessment_title, questions, scoring, false)
    ON CONFLICT (version_code) DO NOTHING;
    IF NOT EXISTS (
        SELECT 1 FROM coach_l1.assessment_versions
        WHERE owner_id IS NULL AND version_code = code AND title = assessment_title
          AND questions_json = questions AND scoring_rules_json = scoring
    ) THEN
        RAISE EXCEPTION 'published assessment version differs from domain configuration';
    END IF;
    UPDATE coach_l1.assessment_versions SET is_active = false
    WHERE owner_id IS NULL AND version_code = 'sample-fa-1' AND is_active;
    UPDATE coach_l1.assessment_versions SET is_active = true
    WHERE owner_id IS NULL AND version_code = code;
END;
$$;
ALTER TABLE coach_l1.assessment_versions FORCE ROW LEVEL SECURITY;

COMMIT;
