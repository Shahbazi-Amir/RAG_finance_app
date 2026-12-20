"""Wire models for owner-scoped REST operations.

The signed handlers validate their original bytes and emit JSONResponse directly.
These models describe that wire format without consuming or rewriting the body.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from apps.api.routers.coaching import CoachingAction, CoachingCheckin, CoachingRoadmap, NextBestAction, RoadmapItem
from src.phase4.orchestrator.chat_actions import ChatAction
from src.phase4.profile.memory import MemoryInput, MemoryProfile


class TransactionInput(BaseModel):
    direction: Literal['income', 'expense']
    amount_toman: int | str
    occurred_at: str
    category: str = ''
    description: str = ''
    account: str | None = None


class TransactionData(TransactionInput):
    amount_toman: int
    category: str
    description: str
    account: str | None


class Transaction(TransactionData):
    id: str
    source: str


class Transactions(BaseModel):
    items: list[Transaction]


class Deleted(BaseModel):
    deleted: bool


class MonthlyLedger(BaseModel):
    month: str
    income_toman: int
    expense_toman: int
    net_toman: int
    count: int


class SmsInput(BaseModel):
    text: str


class SmsConfirmation(SmsInput):
    preview_id: str
    selected: list[int]


class PreviewRow(BaseModel):
    row: int
    sheet: str | None = None
    record: int | None = None
    transaction: TransactionData | None = None
    error: str | None = None
    duplicate_in_ledger: bool | None = None
    duplicate_in_input: bool | None = None


class LedgerPreview(BaseModel):
    preview_id: str
    rows: list[PreviewRow]


class InsertedRow(BaseModel):
    row: int
    transaction: Transaction


class LedgerConfirmation(BaseModel):
    inserted: list[InsertedRow]
    duplicate_rows: list[int]


class TicketInput(BaseModel):
    subject: str
    category: Literal['technical', 'billing', 'account', 'content', 'other']
    message: str


class Ticket(TicketInput):
    id: str
    owner_id: str
    status: Literal['open', 'in_progress', 'resolved']
    response: str | None
    created_at: str
    updated_at: str


class TicketReply(BaseModel):
    status: Literal['in_progress', 'resolved']
    response: str


class PaymentInput(BaseModel):
    request_key: str
    plan_code: Literal['education', 'consultation', 'professional', 'organization']


class PaymentCallback(BaseModel):
    authority: str
    outcome: Literal['verified', 'failed', 'cancelled'] = 'verified'
    Status: Literal['OK', 'NOK'] = 'OK'


class PaymentOrder(PaymentInput):
    id: str
    amount_toman: int
    mode: str
    provider: str
    status: str
    authority: str | None
    checkout_url: str | None
    verification_reference: str | None
    created_at: str
    verified_at: str | None


class Plan(BaseModel):
    code: str
    title: str
    tier: int
    question_limit: int
    token_limit: int
    modules: list[str]
    price_toman: int


class PlanUpdate(BaseModel):
    question_limit: int | None = None
    token_limit: int | None = None
    modules: list[str] | None = None
    price_toman: int | None = None


class Question(BaseModel):
    model_config = ConfigDict(extra='allow')
    id: str
    text: str
    group: str | None = None
    choices: dict[str, str] | None = None


class AttemptInput(BaseModel):
    version_code: str
    revision: int
    pack_code: str | None = None


class DraftInput(AttemptInput):
    answers: dict[str, str]


class Attempt(BaseModel):
    version_code: str
    status: str
    revision: int
    answers_json: dict[str, str]
    computed_result_json: dict[str, Any] | None = None
    updated_at: str
    submitted_at: str | None = None
    title: str | None = None
    questions_json: list[Question] | None = None
    renderer_type: str | None = None
    pack_code: str | None = None


class DraftResponse(BaseModel):
    draft: Attempt | None


class AttemptResponse(BaseModel):
    attempt: Attempt


class ActionInput(BaseModel):
    title: str
    category: Literal['budget', 'debt', 'savings', 'emergency', 'planning']
    priority: Literal['high', 'medium', 'low']
    source: Literal['manual', 'chat']


class GenerateActions(BaseModel):
    generate: Literal[True]


class CompleteAction(BaseModel):
    is_completed: bool


class CashItem(BaseModel):
    title: str
    amount: int | str


class Asset(CashItem):
    asset_class: str
    is_income_generating: bool
    is_insured: bool
    risk_insurance_plan: str | None = None


class Debt(BaseModel):
    title: str
    balance: int | str
    monthly_installment: int | str
    lender: str | None = None
    received_amount: int | str | None = None
    finance_cost: int | str | None = None
    remaining_installments: int | None = None
    settlement_date: str | None = None


class FundAccount(BaseModel):
    bank: str | None = None
    account: str | None = None
    goals: list[str] | None = None


class FundMetadata(BaseModel):
    emergency: FundAccount | None = None
    savings: FundAccount | None = None
    giving: FundAccount | None = None


class ProfileDetails(BaseModel):
    emergency_fund_balance: int | str | None = None
    savings_fund_balance: int | str | None = None
    giving_fund_balance: int | str | None = None
    monthly_needs_amount: int | str | None = None
    monthly_wants_amount: int | str | None = None
    monthly_housing_rent: int | str | None = None
    emergency_months_target: int | None = None
    funds_meta_json: FundMetadata | None = None
    cash_items_json: list[CashItem] | None = None
    assets_json: list[Asset] | None = None
    debts_json: list[Debt] | None = None


class ProfileInput(ProfileDetails):
    monthly_income: int | str
    monthly_expenses: int | str
    monthly_installments: int | str
    emergency_fund: int | str
    currency_input_unit: str


class Subscription(BaseModel):
    plan_code: str
    activated_at: str
    expires_at: str
    mode: str


class Usage(BaseModel):
    plan: Plan
    period_start: str
    period_end: str
    questions: int
    tokens: int
    subscription: Subscription | None


class Organization(BaseModel):
    slug: str
    name: str


class Access(BaseModel):
    admin: bool
    specialist: bool | None = None
    organizations: list[Organization]


class KnowledgeSource(BaseModel):
    status: str
    label: str | None = None


class Overview(BaseModel):
    users: int
    profiles: int
    submitted_assessments: int
    action_completion_rate: float
    knowledge_sources: KnowledgeSource


class MemberUpdate(BaseModel):
    org_slug: str | None = None
    role: str | None = None
    is_active: bool | None = None


class Member(BaseModel):
    user_id: str
    org_slug: str
    role: str
    is_active: bool


class Distribution(BaseModel):
    green: float
    yellow: float
    red: float


class SuppressedReport(BaseModel):
    suppressed: Literal[True]
    min_required: int


class HrReport(BaseModel):
    suppressed: Literal[False]
    participation_rate: float
    average_score: float
    distribution: Distribution
    priorities: list[str]


class Assessment(BaseModel):
    version_code: str
    title: str
    questions_json: list[Question]
    created_at: str | None = None
    submitted_result: dict[str, Any] | None
    id: int | None = None
    pack_code: str | None = None
    description: str | None = None
    renderer_type: str | None = None
    status: str | None = None
    is_primary: bool | None = None
    sort_order: int | None = None
    source_reference: dict[str, Any] | None = None
    published_at: str | None = None


class ActiveAssessment(BaseModel):
    assessment: Assessment | None


class PackDetail(BaseModel):
    assessment: Assessment
    draft: Attempt | None
    attempt: Attempt | None


class PackSummary(BaseModel):
    pack_code: str
    title: str
    description: str
    renderer_type: str
    is_primary: bool
    question_count: int
    completion_status: str | None
    latest_result: dict[str, Any] | None
    latest_submitted_at: str | None
    latest_version_code: str | None


class PackList(BaseModel):
    items: list[PackSummary]


class Category(BaseModel):
    pack_code: str
    category: str
    level: int
    estimated_minutes: int
    priority: int
    chat_key: str


class GroupedPack(PackSummary, Category):
    pass


class Hub(BaseModel):
    items: list[GroupedPack]
    categories: list[str]
    recommended_pack: str | None
    limit: int
    offset: int
    total: int


class PackDefinition(BaseModel):
    pack_code: str
    title: str
    description: str = ''
    renderer_type: str
    is_primary: bool = False
    sort_order: int = 100
    source_reference: dict[str, Any] = {}
    questions_json: list[Question]
    scoring_config_json: dict[str, Any] = {}


class PackVersion(PackDefinition):
    id: int
    version_code: str
    status: str
    published_at: str | None
    created_by: str | None


class Versions(BaseModel):
    items: list[PackVersion]


class PackValidation(BaseModel):
    valid: bool
    errors: list[str]


class ChatAssessmentInput(BaseModel):
    pack_code: str | None = None
    chat_key: str | None = None
    operation: Literal['start', 'link', 'answer']
    version_code: str | None = None
    revision: int | None = None
    question_id: str | None = None
    answer: str | None = None


class ChatAssessmentLink(BaseModel):
    pack_code: str
    assessment_url: str
    assessment: Assessment


class ChatAssessmentState(BaseModel):
    pack_code: str
    assessment_url: str
    version_code: str
    status: str
    revision: int
    next_question: Question | None
    result: dict[str, Any] | None


class QueueEntry(BaseModel):
    id: str
    question: str
    occurrences: int
    status: str
    created_at: str


class QueueUpdate(BaseModel):
    status: Literal['pending', 'handled', 'dismissed']


class EnrichmentInput(BaseModel):
    question: str
    content: str
    source_title: str
    credit_role: Literal['direct_author', 'editorial_supervision']
    kind: Literal['approved_answer', 'new_source']
    queue_id: str | None = None


class ReindexDocument(BaseModel):
    kind: str
    question: str
    text: str
    source_title: str
    credit_role: Literal['direct_author', 'editorial_supervision']


class ReindexPackage(BaseModel):
    document_id: str
    revision: int
    operation: Literal['upsert', 'delete']
    document: ReindexDocument | None


class EnrichmentDraft(EnrichmentInput):
    id: str
    owner_id: str | None
    status: str
    approved_by: str | None
    approved_at: str | None
    revision: int
    reindex: ReindexPackage | None = None
    published_at: str | None = None
    sync_status: str | None = None
    synced_revision: int | None = None
    sync_error: str | None = None


class BankEntry(BaseModel):
    id: str
    question: str
    answer: str
    source_title: str
    credit_role: Literal['direct_author', 'editorial_supervision']
    revision: int


class QuestionBank(BaseModel):
    items: list[BankEntry]
    limit: int
    offset: int


class Settings(BaseModel):
    threshold_version: str | None = None
    knowledge_sources: KnowledgeSource | None = None
    review_auto_escalate_debt_ratio_pct: int | None = None
    review_auto_escalate_narrative_assessments: bool | None = None
    upload_max_size_mb: int | None = None
    vision_extraction_enabled: bool | None = None
    memar_emergency_rate_pct: int | None = None
    memar_savings_rate_initial_pct: int | None = None
    memar_savings_rate_post_emergency_pct: int | None = None
    memar_giving_rate_pct: int | None = None
    memar_emergency_months_min: int | None = None
    memar_emergency_months_max: int | None = None
    memar_emergency_months_default: int | None = None
    memar_housing_debt_cap_pct: int | None = None
    memar_opportunity_cost_annual_rate_pct: int | None = None


class Membership(BaseModel):
    org_slug: str
    org_name: str
    role: str
    is_active: bool


class UserSummary(BaseModel):
    user_id: str
    has_profile: bool
    submitted_assessments: int
    completed_actions: int
    memberships: list[Membership]


class Users(BaseModel):
    items: list[UserSummary]
    next_cursor: str | None


class PackUpdate(BaseModel):
    pack_code: str | None = None
    title: str | None = None
    description: str | None = None
    renderer_type: str | None = None
    is_primary: bool | None = None
    sort_order: int | None = None
    source_reference: dict[str, Any] | None = None
    questions_json: list[Question] | None = None
    scoring_config_json: dict[str, Any] | None = None


class PackClone(PackUpdate):
    from_version_id: int


class EnrichmentEdit(BaseModel):
    question: str | None = None
    content: str | None = None
    source_title: str | None = None
    credit_role: Literal['direct_author', 'editorial_supervision'] | None = None


class GenerateDraft(BaseModel):
    question: str


class GeneratedDraft(BaseModel):
    status: str
    mode: str
    content: str
    error: str | None = None


class SyncResult(BaseModel):
    id: str
    revision: int
    sync_status: str
    sync_error: str | None = None
    synced_revision: int | None = None


class Contact(BaseModel):
    name: str | None = None
    phone: str | None = None
    email: str | None = None


class Consent(BaseModel):
    granted: bool
    contact_identity: Contact | None = None


class ReviewRequest(BaseModel):
    source_type: str = 'manual_request'
    source_id: str | None = None
    granted: bool | None = None
    contact_identity: Contact | None = None


class ReviewDecision(BaseModel):
    decision: Literal['approved', 'needs_clarification']
    response: str
    internal_note: str = ''


class ReviewNote(BaseModel):
    visibility: str
    body: str
    author_role: str
    created_at: str


class DraftAnalysis(BaseModel):
    summary: str
    evidence: dict[str, Any]
    next_step: str


class ReviewCard(BaseModel):
    case_code: str
    source_type: str
    trigger_reason: str
    priority: str
    status: str
    identity_consent_granted: bool
    created_at: str
    updated_at: str
    reviewed_at: str | None = None
    claimed_by_me: bool | None = None
    can_decide: bool | None = None
    verified_by_specialist: bool | None = None
    final_specialist_response: str | None = None
    clarification: str | None = None
    contact_identity: Contact | None = None
    anonymized_payload_json: dict[str, Any] | None = None
    ai_draft_analysis: DraftAnalysis | None = None
    notes: list[ReviewNote] | None = None


class Reviews(BaseModel):
    items: list[ReviewCard]


class ConsultationInput(BaseModel):
    key: str
    question: str
    concern: str


class ConsultationFinancialStatus(BaseModel):
    monthly_income_toman: int
    monthly_expenses_toman: int
    monthly_installments_toman: int
    emergency_fund_toman: int
    debt_to_income: float | None = None


class ConsultationAssessment(BaseModel):
    pack_code: str
    version_code: str
    result: dict[str, Any]
    submitted_at: str


class ConsultationGoal(BaseModel):
    title: str
    target_amount_toman: int | None = None
    horizon: Literal["short", "medium", "long"] | None = None


class ConsultationMemory(BaseModel):
    occupation: str | None = None
    income_stability: str | None = None
    family_status: str | None = None
    dependents_count: int | None = None
    housing_status: str | None = None
    primary_concern: str | None = None
    goals_json: list[ConsultationGoal] | None = None
    constraints_json: list[str] | None = None


class ConsultationPackage(BaseModel):
    question: str
    concern: str
    financial_status: ConsultationFinancialStatus
    assessments: list[ConsultationAssessment]
    qualitative_profile: ConsultationMemory | None = None


class PackageResponse(BaseModel):
    case_code: str
    package: ConsultationPackage
    audio_available: bool


class AudioMetadata(BaseModel):
    format: str
    size_bytes: int
    published: bool


class WorksheetInput(BaseModel):
    worksheet_type: Literal['purchase_filter', 'investment_charter', 'risk_insurance_checklist', 'money_beliefs']
    title: str
    payload_json: dict[str, Any]
    status: Literal['draft', 'active', 'completed'] = 'draft'


class Worksheet(WorksheetInput):
    id: str
    computed_summary_json: dict[str, Any]
    created_at: str
    updated_at: str


class Worksheets(BaseModel):
    items: list[Worksheet]


class WorksheetResponse(BaseModel):
    item: Worksheet


class ThreeFunds(BaseModel):
    emergency_months_target: int
    emergency_target: str
    is_emergency_complete: bool
    emergency_progress_pct: float | None
    balances: dict[str, str]
    monthly_rates_pct: dict[str, int]
    monthly_contributions: dict[str, str]


class BalanceSheet(BaseModel):
    cash_total: str
    funds_total: str
    assets_total: str
    debts_total: str
    net_worth: str
    income_generating_ratio_pct: float | None
    insured_assets_ratio_pct: float | None


class BudgetCircle(BaseModel):
    amounts: dict[str, str]
    shares_of_income_pct: dict[str, float | None]
    shares_of_expenses_pct: dict[str, float | None]
    shares_of_allocated_pct: dict[str, float | None]
    housing_and_installments: str
    housing_debt_ratio_pct: float | None
    housing_debt_cap_pct: int
    is_over_housing_debt_cap: bool


class FinancialSummary(BaseModel):
    rules: dict[str, int]
    three_funds: ThreeFunds
    balance_sheet: BalanceSheet
    budget_circle: BudgetCircle


class MemarSummary(BaseModel):
    summary: FinancialSummary | None
    profile: ProfileInput | None
    rules: dict[str, int]


class Document(BaseModel):
    id: str
    original_filename: str
    source_kind: str
    mime_type: str
    size_bytes: int
    sha256_hex: str
    exif_stripped: bool
    extraction_method: str | None
    status: str
    error_message: str | None
    created_at: str
    updated_at: str


class Documents(BaseModel):
    items: list[Document]


class DocumentProfile(ProfileDetails):
    monthly_income: int | str | None = None
    monthly_expenses: int | str | None = None
    monthly_installments: int | str | None = None
    emergency_fund: int | str | None = None


class DocumentTransaction(BaseModel):
    type: Literal['income', 'expense']
    amount: int | str
    date: str = ''
    description: str = ''
    category: str = ''


class DocumentPayloadInput(BaseModel):
    profile: DocumentProfile | None = None
    transactions: list[DocumentTransaction] | None = None
    worksheet: WorksheetInput | None = None


class DocumentPayload(DocumentPayloadInput):
    profile: DocumentProfile
    transactions: list[DocumentTransaction]


class DocumentDraft(BaseModel):
    id: str
    document_id: str
    target_type: str
    extracted_payload_json: DocumentPayload
    edited_payload_json: DocumentPayload | None
    warnings_json: list[str]
    confidence_meta_json: dict[str, Any]
    status: str
    confirmed_at: str | None
    committed_ref_json: dict[str, Any] | None
    revision: int
    created_at: str
    updated_at: str


class DocumentDetail(BaseModel):
    document: Document
    draft: DocumentDraft | None


class Revision(BaseModel):
    revision: int | None = None


class EditDocument(Revision):
    payload: DocumentPayloadInput
    target_type: str | None = None


class DocumentResult(BaseModel):
    draft: DocumentDraft


class EventInput(BaseModel):
    source: Literal['chat', 'sms']
    text: str
    idempotency_key: str


class OnboardingProfile(BaseModel):
    monthly_income: int | str
    monthly_expenses: int | str
    monthly_installments: int | str
    emergency_fund: int | str
    currency_input_unit: str


class TurnInput(BaseModel):
    question: str
    idempotency_key: str
    tool: str | None = None
    lesson: list[str] | None = None
    connected: bool | None = None
    profile: OnboardingProfile | None = None
    concern: str | None = None
    conversation_id: str | None = None
    clarification_message_id: str | None = None


class TurnHistoryRef(BaseModel):
    conversation_id: str
    message_id: str


class HealthWidget(BaseModel):
    kind: Literal['financial_health']
    score: int
    monthly_surplus_toman: str
    dti: float | None
    emergency_coverage_months: float | None


class ChecklistTask(BaseModel):
    id: str
    title: str
    is_completed: bool


class ChecklistWidget(BaseModel):
    kind: Literal['action_checklist']
    tasks: list[ChecklistTask]


class LessonSource(BaseModel):
    title: str
    direct_author: str | None
    editorial_supervision: str | None
    locator: str


class MicroQuizWidget(BaseModel):
    kind: Literal['micro_quiz']
    title: str
    tip: str
    question: str
    options: list[str]
    correct: int
    explanation: str
    lesson: list[str]
    source: LessonSource | None


class SnapshotDeltaWidget(BaseModel):
    kind: Literal['snapshot_delta']
    event_type: str
    source: str
    label: str | None = None
    previous_toman: str
    new_toman: str
    score_before: int | None
    score_after: int | None
    score_change: int | None


class ClarificationWidget(BaseModel):
    kind: Literal['clarification']
    options: list[str]


class FinancialHealthCard(BaseModel):
    kind: Literal["financial_health_summary"]
    monthly_cashflow_toman: int | None
    health_score: int | None
    debt_ratio: float | None
    emergency_months: float | None
    three_funds: ThreeFunds | None


class CompetencyLadderCard(BaseModel):
    kind: Literal["competency_ladder"]
    current: str | None
    next: str | None
    focus: str


class RoadmapCard(BaseModel):
    kind: Literal["coaching_roadmap"]
    roadmap: CoachingRoadmap
    next_best_action: NextBestAction | None


class CheckinCard(BaseModel):
    kind: Literal["checkin_progress"]
    checkin: CoachingCheckin


class ActionChecklistCard(BaseModel):
    kind: Literal["action_checklist"]
    items: list[CoachingAction]


class LedgerSummaryCard(BaseModel):
    kind: Literal["ledger_summary"]
    monthly: MonthlyLedger
    recent: list[Transaction]


class AssessmentChoice(BaseModel):
    id: str
    label: str


class AssessmentStepCardData(BaseModel):
    pack_code: str
    version_code: str
    title: str
    revision: int
    answered: int
    total: int
    submitted: bool
    question_id: str | None
    question_text: str | None
    choices: list[AssessmentChoice]


class AssessmentStepCard(BaseModel):
    kind: Literal["assessment_card"]
    step: AssessmentStepCardData | None


class LearningRecommendationCard(BaseModel):
    kind: Literal["learning_recommendation"]
    lesson: Lesson | None
    course_code: str | None
    worksheet_code: str | None


class ConsultationPreviewCard(BaseModel):
    kind: Literal["consultation_package_preview"]
    ready: bool
    missing_fields: list[str]
    financial_status: ConsultationFinancialStatus | None
    has_base_assessment: bool | None
    primary_concern: str | None


class PlanQuotaCard(BaseModel):
    kind: Literal["plan_quota_status"]
    usage: Usage
    remaining_questions: int
    remaining_tokens: int


ChatCard = Annotated[
    FinancialHealthCard | CompetencyLadderCard | RoadmapCard | CheckinCard | ActionChecklistCard |
    LedgerSummaryCard | AssessmentStepCard | LearningRecommendationCard | ConsultationPreviewCard | PlanQuotaCard,
    Field(discriminator="kind"),
]


class ChatAssessmentSaved(BaseModel):
    version_code: str
    status: Literal["draft", "submitted"]
    revision: int
    answers_json: dict[str, str]
    computed_result_json: dict[str, Any] | None


class ChatLessonSaved(BaseModel):
    course: str
    lesson: str
    score: int


class ChatProfileSaved(BaseModel):
    id: int
    monthly_income_toman: int
    monthly_expenses_toman: int
    monthly_installments_toman: int
    emergency_fund_toman: int
    currency_input_unit: str
    formula_version: str
    computed_metrics: dict[str, Any]
    created_at: str
    updated_at: str


class ChatConsultationIncomplete(BaseModel):
    error: Literal["profile_incomplete"]
    missing_fields: list[str]


class ChatActionResult(BaseModel):
    ok: bool
    action_type: Literal["toggle_action_task", "promote_roadmap_item", "update_roadmap_item_status",
                         "record_checkin", "answer_assessment_step", "submit_consultation_request",
                         "complete_lesson_step", "confirm_financial_proposal"]
    summary_fa: str
    result: CoachingAction | RoadmapItem | CoachingCheckin | ChatAssessmentSaved | ReviewCard | ChatConsultationIncomplete | ChatLessonSaved | ChatProfileSaved | Transaction
    refreshed_cards: list[ChatCard]
    next_chat_actions: list[ChatAction]


class TurnResult(BaseModel):
    ui_cards: list[ChatCard] | None = None
    chat_actions: list[ChatAction] | None = None
    positioning_question: str | None = None
    memory_updates: list[str] | None = None
    reply: str
    widgets: list[HealthWidget | ChecklistWidget | MicroQuizWidget | SnapshotDeltaWidget | ClarificationWidget]
    needs_snapshot: bool | None = None
    clarification: dict[str, Any] | None = None
    history: TurnHistoryRef | None = None


class TurnKey(BaseModel):
    idempotency_key: str


class TurnStatus(BaseModel):
    state: Literal['READY', 'UNKNOWN', 'CANCELLED']
    question: str | None = None
    result: TurnResult | None = None


class TurnHistory(BaseModel):
    conversation_id: str
    owner_user_id: str
    results: dict[str, TurnResult]


class Certificate(BaseModel):
    code: str
    recipient: str
    issued_at: str
    score: int


class CertificateVerification(BaseModel):
    code: str
    issued_at: str
    score: int
    course_code: str | None = None


class CertificateInput(BaseModel):
    name: str
    course: str | None = None


class VerifyCertificate(BaseModel):
    code: str


class QuizQuestion(BaseModel):
    text: str
    choices: list[str]


class Quiz(BaseModel):
    code: str
    score: int | None
    questions: list[QuizQuestion]


class Lesson(BaseModel):
    code: str
    title: str
    summary: str
    example: str
    minutes: int
    video_url: str | None
    completed: bool


class Chapter(BaseModel):
    code: str
    title: str
    lessons: list[Lesson]
    quiz: Quiz


class Course(BaseModel):
    code: str
    title: str
    description: str
    instructor: str
    video_url: str | None
    minutes: int
    chapters: list[Chapter]
    pretest: Quiz
    progress: int
    completed: int
    total: int
    assessment_completed: bool
    eligible: bool
    certificate: Certificate | None


class Courses(BaseModel):
    courses: list[Course]


class ActivityInput(BaseModel):
    course: str
    item: str
    answers: list[int] | None = None


class ActivityResult(Courses):
    score: int


class RelatedLesson(BaseModel):
    section: str
    code: str


class Module(BaseModel):
    code: str
    title: str
    lesson: str
    example: str
    video_url: str | None
    related: RelatedLesson | None
    questions: list[QuizQuestion]
    best_correct: int | None
    completed: bool


class Recommendation(BaseModel):
    code: str
    reason: str


class LearningDashboard(BaseModel):
    modules: list[Module]
    total: int
    completed: int
    pass_correct: int
    assessment_completed: bool
    eligible: bool
    recommendation: Recommendation | None
    certificate: Certificate | None


class QuizInput(BaseModel):
    module: str
    answers: list[int]


class QuizResult(BaseModel):
    correct: int
    dashboard: LearningDashboard


class Preferences(BaseModel):
    answer_style: Literal['standard', 'concise', 'step_by_step']
    profile_enabled: bool
    documents_enabled: bool


class EducationPath(BaseModel):
    course: str
    chapter: str
    lesson: str
    title: str
    exercise: str
    reason: str


class PreferencesResult(BaseModel):
    preferences: Preferences
    path: EducationPath | None


class AcademyInput(BaseModel):
    question: str
    connected: bool
    lesson: list[str] | None = None
    confirm: int | None = None


class FinancialProposal(BaseModel):
    snapshot: int
    amounts: dict[str, str]


class LessonReference(BaseModel):
    course: str
    course_title: str
    chapter: str
    chapter_title: str
    chapter_number: int
    lesson: str
    lesson_title: str
    lesson_number: int
    tip: str


class AcademyResult(BaseModel):
    saved: bool | None = None
    reply: str | None = None
    proposal: FinancialProposal | None = None
    reference: LessonReference | None = None


# Keys include the verb because collection reads and writes have different contracts.
# Values are (response type, request type, success status).
CONTRACTS = {
    ("get", "/v1/profile/memory"): (MemoryProfile, None, 200),
    ("put", "/v1/profile/memory"): (MemoryProfile, MemoryInput, 200),
    ("delete", "/v1/profile/memory/{field}"): (MemoryProfile, None, 200),
    ('get', '/v1/ledger'): (Transactions, None, 200),
    ('post', '/v1/ledger'): (Transaction, TransactionInput, 201),
    ('put', '/v1/ledger/{ident}'): (Transaction, TransactionInput, 200),
    ('delete', '/v1/ledger/{ident}'): (Deleted, None, 200),
    ('get', '/v1/ledger/monthly'): (MonthlyLedger, None, 200),
    ('post', '/v1/ledger/sms/preview'): (LedgerPreview, SmsInput, 200),
    ('post', '/v1/ledger/sms/confirm'): (LedgerConfirmation, SmsConfirmation, 200),
    ('post', '/v1/ledger/tabular/preview'): (LedgerPreview, None, 200),
    ('post', '/v1/ledger/tabular/confirm'): (LedgerConfirmation, None, 200),
    ('get', '/v1/support/tickets'): (list[Ticket], None, 200),
    ('post', '/v1/support/tickets'): (Ticket, TicketInput, 201),
    ('get', '/v1/support/tickets/{ticket_id}'): (Ticket, None, 200),
    ('patch', '/v1/support/tickets/{ticket_id}'): (Ticket, TicketInput, 200),
    ('get', '/v1/admin/support/tickets'): (list[Ticket], None, 200),
    ('post', '/v1/admin/support/tickets/{ticket_id}/response'): (Ticket, TicketReply, 200),
    ('get', '/v1/billing/plans'): (list[Plan], None, 200),
    ('patch', '/v1/admin/billing/plans/{code}'): (Plan, PlanUpdate, 200),
    ('get', '/v1/billing/payments'): (list[PaymentOrder], None, 200),
    ('post', '/v1/billing/payments'): (PaymentOrder, PaymentInput, 201),
    ('post', '/v1/billing/payments/{order_id}/callback'): (PaymentOrder, PaymentCallback, 200),
    ('get', '/v1/assessments/draft'): (DraftResponse, None, 200),
    ('put', '/v1/assessments/draft'): (DraftResponse, DraftInput, 200),
    ('post', '/v1/assessments/submit'): (AttemptResponse, AttemptInput, 200),
    ('get', '/v1/billing/usage'): (Usage, None, 200),
    ('get', '/v1/coach-access'): (Access, None, 200),
    ('get', '/v1/admin/overview'): (Overview, None, 200),
    ('patch', '/v1/admin/users/{user_id}'): (Member, MemberUpdate, 200),
    ('get', '/v1/hr/report'): (HrReport | SuppressedReport, None, 200),
    ('get', '/v1/assessments/active'): (ActiveAssessment, None, 200),
    ('get', '/v1/assessments/packs'): (PackList, None, 200),
    ('get', '/v1/assessments/packs/{pack_code}'): (PackDetail, None, 200),
    ('get', '/v1/assessments/hub'): (Hub, None, 200),
    ('put', '/v1/admin/assessment-categories'): (list[Category], Category, 200),
    ('get', '/v1/admin/assessment-packs'): (Versions, None, 200),
    ('post', '/v1/admin/assessment-packs/import'): (PackVersion, PackDefinition, 200),
    ('post', '/v1/admin/assessment-packs/{version_id}/validate'): (PackValidation, None, 200),
    ('post', '/v1/admin/assessment-packs/{version_id}/publish'): (PackVersion, None, 200),
    ('post', '/v1/admin/assessment-packs/{version_id}/archive'): (PackVersion, None, 200),
    ('get', '/v1/admin/assessment-packs/{version_id}/export'): (PackDefinition, None, 200),
    ('post', '/v1/assessments/chat'): (ChatAssessmentLink | ChatAssessmentState, ChatAssessmentInput, 200),
    ('post', '/v1/coach/assessments'): (ChatAssessmentLink | ChatAssessmentState, ChatAssessmentInput, 200),
    ('get', '/v1/admin/enrichment/queue'): (list[QueueEntry], None, 200),
    ('patch', '/v1/admin/enrichment/queue/{item_id}'): (QueueEntry, QueueUpdate, 200),
    ('get', '/v1/admin/enrichment/drafts'): (list[EnrichmentDraft], None, 200),
    ('post', '/v1/admin/enrichment/drafts'): (EnrichmentDraft, EnrichmentInput, 201),
    ('get', '/v1/qa-bank'): (QuestionBank, None, 200),
    ('get', '/v1/specialist/enrichment/drafts'): (list[EnrichmentDraft], None, 200),
    ('get', '/v1/admin/users'): (Users, None, 200),
    ('get', '/v1/admin/settings'): (Settings, None, 200),
    ('put', '/v1/admin/settings'): (Settings, Settings, 200),
    ('post', '/v1/admin/assessment-packs'): (PackVersion, PackDefinition | PackClone, 200),
    ('put', '/v1/admin/assessment-packs/{version_id}'): (PackVersion, PackUpdate, 200),
    ('patch', '/v1/admin/enrichment/drafts/{item_id}'): (EnrichmentDraft, EnrichmentEdit, 200),
    ('post', '/v1/admin/enrichment/generate'): (GeneratedDraft, GenerateDraft, 200),
    ('get', '/v1/admin/enrichment/index-sync'): (list[SyncResult], None, 200),
    ('post', '/v1/admin/enrichment/drafts/{item_id}/sync'): (SyncResult, None, 200),
    ('get', '/v1/reviews/my'): (Reviews, None, 200),
    ('post', '/v1/reviews/request'): (ReviewCard, ReviewRequest, 201),
    ('post', '/v1/reviews/{review_id}/consent'): (ReviewCard, Consent, 200),
    ('get', '/v1/specialist/reviews'): (Reviews, None, 200),
    ('get', '/v1/specialist/reviews/{review_id}'): (ReviewCard, None, 200),
    ('post', '/v1/specialist/reviews/{review_id}/claim'): (ReviewCard, None, 200),
    ('post', '/v1/specialist/reviews/{review_id}/decision'): (ReviewCard, ReviewDecision, 200),
    ('post', '/v1/reviews/consultation'): (ReviewCard, ConsultationInput, 201),
    ('get', '/v1/reviews/{review_id}/package'): (PackageResponse, None, 200),
    ('post', '/v1/specialist/reviews/{review_id}/audio/{kind}'): (AudioMetadata, None, 201),
    ('post', '/v1/specialist/reviews/{review_id}/audio-publish'): (AudioMetadata, None, 200),
    ('get', '/v1/worksheets'): (Worksheets, None, 200),
    ('post', '/v1/worksheets'): (WorksheetResponse, WorksheetInput, 201),
    ('put', '/v1/worksheets/{worksheet_id}'): (WorksheetResponse, WorksheetInput, 200),
    ('get', '/v1/profile/memar-summary'): (MemarSummary, None, 200),
    ('put', '/v1/profile/memar-summary'): (MemarSummary, ProfileInput, 200),
    ('get', '/v1/documents'): (Documents, None, 200),
    ('get', '/v1/documents/{ident}'): (DocumentDetail, None, 200),
    ('post', '/v1/documents/upload'): (DocumentDetail, None, 201),
    ('delete', '/v1/documents/{ident}'): (Deleted, None, 200),
    ('put', '/v1/documents/drafts/{ident}'): (DocumentResult, EditDocument, 200),
    ('post', '/v1/documents/drafts/{ident}/confirm'): (DocumentResult, Revision, 200),
    ('post', '/v1/documents/drafts/{ident}/discard'): (DocumentResult, Revision, 200),
    ('post', '/v1/coach/events/ingest'): (TurnResult, EventInput, 200),
    ('post', '/v1/coach/chat-actions/execute'): (ChatActionResult, ChatAction, 200),
    ('post', '/v1/coach/turns'): (TurnResult | None, TurnInput, 200),
    ('post', '/v1/coach/turns/cancel'): (TurnStatus, TurnKey, 200),
    ('get', '/v1/coach/turns/status'): (TurnStatus, None, 200),
    ('get', '/v1/coach/turns/history'): (TurnHistory, None, 200),
    ('get', '/v1/learning'): (LearningDashboard, None, 200),
    ('get', '/v1/learning/courses'): (Courses, None, 200),
    ('post', '/v1/learning/activity'): (ActivityResult, ActivityInput, 200),
    ('get', '/v1/learning/preferences'): (PreferencesResult, None, 200),
    ('post', '/v1/learning/preferences'): (PreferencesResult, Preferences, 200),
    ('post', '/v1/learning/quiz'): (QuizResult, QuizInput, 200),
    ('post', '/v1/learning/certificate'): (Certificate, CertificateInput, 200),
    ('post', '/v1/learning/verify'): (CertificateVerification, VerifyCertificate, 200),
    ('post', '/v1/learning/coach'): (AcademyResult, AcademyInput, 200),
}

for operation in ('review', 'approve', 'publish', 'rollback', 'unpublish'):
    CONTRACTS['post', '/v1/admin/enrichment/drafts/{item_id}/' + operation] = (EnrichmentDraft, None, 200)
CONTRACTS['get', '/v1/admin/enrichment/drafts/{item_id}/export'] = (EnrichmentDraft, None, 200)

# Query parameters parsed directly from signed raw requests by the existing handlers.
QUERY_PARAMETERS = {
    ('get', '/v1/ledger'): {'source': str, 'direction': Literal['income', 'expense'],
                         'category': str, 'from': str, 'to': str, 'limit': int, 'offset': int},
    ('get', '/v1/ledger/monthly'): {'month': str},
    ('get', '/v1/assessments/active'): {'pack_code': str},
    ('get', '/v1/assessments/draft'): {'pack_code': str},
    ('put', '/v1/assessments/draft'): {'pack_code': str},
    ('post', '/v1/assessments/submit'): {'pack_code': str},
    ('get', '/v1/assessments/hub'): {'category': str, 'status': Literal['draft', 'submitted', 'not_started'],
                                  'limit': int, 'offset': int},
    ('get', '/v1/admin/users'): {'cursor': str},
    ('get', '/v1/hr/report'): {'org': str},
    ('get', '/v1/qa-bank'): {'q': str, 'limit': int, 'offset': int},
    ('get', '/v1/admin/enrichment/index-sync'): {'offset': int},
    ('get', '/v1/worksheets'): {'worksheet_type': str},
    ('get', '/v1/specialist/reviews'): {'status': str, 'priority': str},
    ('get', '/v1/support/tickets'): {'status': str, 'offset': int},
    ('get', '/v1/admin/support/tickets'): {'status': str, 'offset': int},
    ('get', '/v1/coach/turns/status'): {'idempotency_key': str},
    ('get', '/v1/coach/turns/history'): {'conversation_id': str, 'message_ids': str},
}
REQUIRED_QUERY_PARAMETERS = {'month', 'idempotency_key', 'conversation_id', 'message_ids'}
