"""Owner-scoped qualitative facts and non-destructive, versioned updates."""

from datetime import datetime
from hashlib import sha256
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from src.phase4.calculators.currency import normalize_toman
from src.phase4.reviews.sanitizer import scrub_text


SCALARS = ('occupation', 'income_stability', 'family_status', 'dependents_count', 'housing_status', 'primary_concern')
FIELDS = (*SCALARS, 'goals_json', 'constraints_json')


class GoalInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=160)
    target_amount_toman: StrictInt | str | None = None
    horizon: Literal['short', 'medium', 'long'] | None = None


class Goal(GoalInput):
    id: str
    target_amount_toman: int | None = None


class MemoryInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    occupation: str | None = Field(default=None, max_length=160)
    income_stability: str | None = Field(default=None, max_length=80)
    family_status: str | None = Field(default=None, max_length=80)
    dependents_count: StrictInt | None = Field(default=None, ge=0, le=100)
    housing_status: str | None = Field(default=None, max_length=80)
    primary_concern: str | None = Field(default=None, max_length=300)
    goals_json: list[GoalInput] | None = Field(default=None, max_length=50)
    constraints_json: list[str] | None = Field(default=None, max_length=50)

    @model_validator(mode='after')
    def reject_empty(self):
        if not self.model_fields_set:
            raise ValueError('At least one memory field is required')
        return self


class Provenance(BaseModel):
    source: Literal['chat', 'form', 'consultation']
    revision: int
    updated_at: datetime


class MemoryProfile(BaseModel):
    occupation: str | None = None
    income_stability: str | None = None
    family_status: str | None = None
    dependents_count: int | None = None
    housing_status: str | None = None
    primary_concern: str | None = None
    goals_json: list[Goal] = Field(default_factory=list)
    constraints_json: list[str] = Field(default_factory=list)
    provenance_json: dict[str, Provenance] = Field(default_factory=dict)
    revision: int = 0
    updated_at: datetime | None = None


def clean_text(value, limit):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or any(
            not char.isprintable() and char != '\u200c' for char in value):
        raise ValueError('Invalid qualitative text')
    cleaned = scrub_text(' '.join(value.split()))
    if '[حذف‌شده]' in cleaned or '://' in cleaned:
        raise ValueError('Contact information is not a qualitative fact')
    return cleaned


def normalize_patch(payload):
    model = MemoryInput.model_validate(payload)
    data = model.model_dump(exclude_unset=True)
    for key in SCALARS:
        if key in data and data[key] is not None and key != 'dependents_count':
            data[key] = clean_text(data[key], 300 if key == 'primary_concern' else 160)
    if 'goals_json' in data:
        goals = []
        for goal in data['goals_json'] or []:
            title = clean_text(goal['title'], 160)
            amount = goal.get('target_amount_toman')
            amount = normalize_toman(amount) if amount is not None else None
            if amount is not None and amount < 0:
                raise ValueError('Invalid goal amount')
            goals.append({**goal, 'title': title, 'target_amount_toman': amount,
                          'id': sha256(title.casefold().encode()).hexdigest()[:24]})
        data['goals_json'] = goals
    if 'constraints_json' in data:
        data['constraints_json'] = [clean_text(value, 160) for value in (data['constraints_json'] or [])]
    return data


def get_memory(conn, owner):
    row = conn.execute('SELECT * FROM coach_l1.qualitative_profiles WHERE owner_id=%s', (owner,)).fetchone()
    return {key: value for key, value in row.items() if key != 'owner_id'} if row else MemoryProfile().model_dump()


def _lock(conn, owner):
    # Same lock shared by profile writes and the financial gate.
    conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,25))', (owner,))


def _write(conn, owner, current, changed, source):
    if not changed:
        return current, []
    revision = current['revision'] + 1
    updated = conn.execute('SELECT clock_timestamp() AS now').fetchone()['now']
    provenance = {**current['provenance_json']}
    for field in changed:
        provenance[field] = {'source': source, 'revision': revision, 'updated_at': updated.isoformat()}
    values = {**current, **changed}
    row = conn.execute('''INSERT INTO coach_l1.qualitative_profiles
           (owner_id, occupation, income_stability, family_status, dependents_count, housing_status,
            primary_concern, goals_json, constraints_json, provenance_json, revision, updated_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s)
           ON CONFLICT (owner_id) DO UPDATE SET occupation=EXCLUDED.occupation,
             income_stability=EXCLUDED.income_stability, family_status=EXCLUDED.family_status,
             dependents_count=EXCLUDED.dependents_count, housing_status=EXCLUDED.housing_status,
             primary_concern=EXCLUDED.primary_concern, goals_json=EXCLUDED.goals_json,
             constraints_json=EXCLUDED.constraints_json, provenance_json=EXCLUDED.provenance_json,
             revision=EXCLUDED.revision, updated_at=EXCLUDED.updated_at RETURNING *''',
        (owner, *(values[field] for field in SCALARS), json.dumps(values['goals_json'], ensure_ascii=False),
         json.dumps(values['constraints_json'], ensure_ascii=False), json.dumps(provenance, ensure_ascii=False),
         revision, updated)).fetchone()
    return {key: value for key, value in row.items() if key != 'owner_id'}, list(changed)


def merge_memory(conn, owner, payload, *, source='form'):
    patch = normalize_patch(payload)
    _lock(conn, owner)
    current = get_memory(conn, owner)
    if 'goals_json' in patch:
        goals = {goal['id']: goal for goal in current['goals_json']}
        for goal in patch['goals_json']:
            previous = goals.get(goal['id'], {})
            goals[goal['id']] = {**previous, **{key: value for key, value in goal.items() if value is not None}}
            goals[goal['id']].setdefault('target_amount_toman', None)
            goals[goal['id']].setdefault('horizon', None)
        if len(goals) > 50:
            raise ValueError('Too many goals')
        patch['goals_json'] = list(goals.values())
    if 'constraints_json' in patch:
        patch['constraints_json'] = list(dict.fromkeys(current['constraints_json'] + patch['constraints_json']))
        if len(patch['constraints_json']) > 50:
            raise ValueError('Too many constraints')
    return _write(conn, owner, current, {field: value for field, value in patch.items() if current[field] != value}, source)


def delete_memory(conn, owner, field):
    _lock(conn, owner)
    current = get_memory(conn, owner)
    if field.startswith(('goal:', 'goal-')):
        goal_id = field[5:]
        if not any(goal['id'] == goal_id for goal in current['goals_json']):
            raise LookupError('Goal not found')
        field, value = 'goals_json', [goal for goal in current['goals_json'] if goal['id'] != goal_id]
    elif field in FIELDS:
        value = [] if field in ('goals_json', 'constraints_json') else None
    else:
        raise LookupError('Memory field not found')
    return _write(conn, owner, current, {field: value} if current[field] != value else {}, 'form')[0]


def apply_chat_facts(conn, owner, decision, question):
    from src.phase4.assessments.personalization import preferences
    from dataclasses import asdict
    from src.phase4.orchestrator.qualitative import is_nonliteral, parse_facts

    facts = getattr(decision, 'qualitative_facts', ())
    if not facts or is_nonliteral(question):
        return []
    # Revalidate literal ownership at the persistence boundary as well.
    try:
        facts = parse_facts({'qualitative_facts': [asdict(fact) for fact in facts]}, question)
    except (TypeError, ValueError):
        return []
    if not facts:
        return []
    _lock(conn, owner)
    if not preferences(conn, owner)['profile_enabled']:
        return []
    patch = {}
    for fact in facts:
        if fact.ownership != 'self':
            continue
        if fact.field == 'goals_json':
            goal = fact.value if isinstance(fact.value, dict) else {'title': fact.value}
            patch.setdefault('goals_json', []).append({**goal, 'horizon': fact.horizon or goal.get('horizon')})
        elif fact.field == 'constraints_json':
            patch.setdefault('constraints_json', []).extend(fact.value if isinstance(fact.value, list) else [fact.value])
        else:
            patch[fact.field] = fact.value
    if not patch:
        return []
    try:
        _, changed = merge_memory(conn, owner, patch, source='chat')
    except ValueError:
        return []
    return changed
