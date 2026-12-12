from typing import Annotated, Literal
import re
import unicodedata
from pydantic import BaseModel, Field, ConfigDict, UUID4, model_validator
class DocumentConfirmation(BaseModel):
    versions: dict[Literal['terms','privacy'], str] = Field(default_factory=dict)

class Register(DocumentConfirmation):
    name: str=Field(min_length=1,max_length=100)
    email: str=Field(min_length=3,max_length=254,pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    password: str=Field(min_length=12,max_length=128)
class Login(BaseModel):
    email: str=Field(max_length=254)
    password: str=Field(max_length=128)
class Role(BaseModel):
    role: Literal['customer','provider']
class BusinessProfile(BaseModel):
    model_config=ConfigDict(extra='forbid', str_strip_whitespace=True)
    company: str=Field(default='',max_length=160)
    industry: str=Field(default='',max_length=120)
class TextIn(BaseModel):
    text: str=Field(min_length=1,max_length=12000)
    request_id: UUID4 | None = None
    automatic_speech: bool = False

Label = Annotated[str, Field(min_length=1, max_length=160)]
Description = Annotated[str, Field(min_length=1, max_length=1000)]


class StructuredEntry(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)


class Requirement(StructuredEntry):
    title: Label
    category: Literal['functional','integration','security','operational']
    priority: Literal['must','should','could']|None = None
    acceptance: Description|None = None
    capability: Label|None = None
    minimum_level: int|None = Field(default=None, ge=0, le=4, strict=True)

    @model_validator(mode='after')
    def validate_minimum_level(self):
        if self.minimum_level is not None and (self.category != 'functional' or self.capability is None):
            raise ValueError('Минимальный уровень указывается для функционального требования с тегом навыка')
        return self


class Metric(StructuredEntry):
    name: Label
    unit: Label|None = None
    baseline: float|None = None
    target: float|None = None
    operator: Literal['lte','gte','eq']|None = None
    method: Description|None = None
    source: Description|None = None


class Competency(StructuredEntry):
    name: Label
    level: int|None = Field(default=None, ge=0, le=4, strict=True)
    example: Description|None = None


class Offering(StructuredEntry):
    name: Label
    maturity: Literal['prototype','pilot','production']|None = None
    integrations: list[Label] = Field(default_factory=list,max_length=10)


class EvidenceClaim(StructuredEntry):
    title: Label
    kind: Literal['portfolio','repository','demo','case','training']
    reference: Description|None = None
    outcome: Description|None = None


# Stage 2 fields live in the existing JSON passport; no database migration is needed.
HypothesisId = Literal['H1','H2','H3','H4']


class PassportMetric(Metric):
    sample: Description|None = None
    period: Description|None = None
    responsible: Label|None = None
    baseline_source: Description|None = None
    baseline_origin: Literal['unknown','customer_reported','document_reported','demo_assumption'] = 'unknown'
    target_origin: Literal['proposed','customer_reported','demo_assumption'] = 'proposed'


class HypothesisSource(StructuredEntry):
    company_id: str = Field(pattern=r'^KUB-(?:SEC-)?[0-9]{3}$')
    url: str = Field(min_length=8,max_length=2048,pattern=r'^https?://')
    relevance: Description|None = None


class Hypothesis(StructuredEntry):
    id: HypothesisId
    title: Label
    action: Description|None = None
    expected_effect: Description|None = None
    basis: Description|None = None
    risk: Description|None = None
    applicability: Description|None = None
    sample: Description|None = None
    comparison: Description|None = None
    measurement: Description|None = None
    success: Description|None = None
    falsification: Description|None = None
    constraints_fit: Literal['unknown','compatible','conflict'] = 'unknown'
    cost_rub: int|None = Field(default=None,ge=0,le=1000000000,strict=True)
    duration_days: int|None = Field(default=None,ge=1,le=3650,strict=True)
    estimate_basis: Description|None = None
    # No independently validated probability data in this release.
    probability: None = None
    probability_reason: Description|None = None
    source_refs: list[HypothesisSource] = Field(default_factory=list,max_length=5)

    @model_validator(mode='after')
    def validate_estimates(self):
        if (self.cost_rub is not None or self.duration_days is not None) and not self.estimate_basis:
            raise ValueError('Укажите основание оценки стоимости или срока')
        if self.probability_reason and re.search(r'\d\s*(?:%|процент)', self.probability_reason, re.I):
            raise ValueError('Вероятность не оценена; укажите недостающие данные без процентов')
        if len({(ref.company_id, ref.url) for ref in self.source_refs}) != len(self.source_refs):
            raise ValueError('Повторная ссылка на одну карточку')
        return self


class CustomerDecision(StructuredEntry):
    hypothesis_id: HypothesisId
    version: int = Field(ge=1,strict=True)
    confirmed_at: Label
    confirmed_by: Label


class DiagnosticClarification(StructuredEntry):
    field: Literal['process','goal','baseline','metrics','decision_process','data','constraints','skills','requirements','budget_rub','deadline_days','scale','impact','other']
    question: Label
    reason: Description

    @model_validator(mode='after')
    def one_question(self):
        if not self.question.endswith('?') or self.question.count('?') != 1 or '\n' in self.question:
            raise ValueError('Нужен один уточняющий вопрос')
        return self


def normalize_legacy_passport(data):
    """Preserve v2.1 text suggestions without treating them as testable hypotheses."""
    if not isinstance(data, dict):
        return data
    old = data.get('hypotheses')
    if isinstance(old, list) and any(isinstance(item, str) for item in old):
        legacy = list(dict.fromkeys([*(data.get('legacy_hypotheses') or []),
                                    *(item for item in old if isinstance(item, str))]))
        return {**data, 'legacy_hypotheses': legacy,
                'hypotheses': [item for item in old if not isinstance(item, str)]}
    return data


def hypothesis_identity(value):
    value = unicodedata.normalize('NFKC', value or '').casefold().replace('ё','е')
    return ' '.join(re.findall(r'\w+', value))


class Passport(BaseModel):
    model_config=ConfigDict(extra='forbid')
    industry: str|None=None
    process: str|None=None
    pain: str|None=None
    baseline: str|None=None
    goal: str|None=None
    kpi: list[str]=Field(default_factory=list,max_length=10)
    metrics: list[PassportMetric]=Field(default_factory=list,max_length=10)
    requirements: list[Requirement]=Field(default_factory=list,max_length=20)
    scale: Description|None=None
    impact: Description|None=None
    decision_process: Description|None=None
    data: str|None=None
    constraints: str|None=None
    budget_rub: int|None=Field(default=None,ge=0,le=1000000000)
    deadline_days: int|None=Field(default=None,ge=1,le=3650)
    skills: list[str]=Field(default_factory=list,max_length=20)
    hypotheses: list[Hypothesis]=Field(default_factory=list,max_length=4)
    legacy_hypotheses: list[str]=Field(default_factory=list,max_length=20)
    unknown_fields: list[Label]=Field(default_factory=list,max_length=30)
    recommendation_id: HypothesisId|None = None
    recommendation_reason: Description|None = None
    decision: CustomerDecision|None = None
    route: Literal['buy','adapt','build','non_ai','unknown']='unknown'

    @model_validator(mode='before')
    @classmethod
    def legacy(cls, data):
        return normalize_legacy_passport(data)

    @model_validator(mode='after')
    def distinct_hypotheses(self):
        for field in ('id','title','action'):
            values = [hypothesis_identity(getattr(h,field)) for h in self.hypotheses if getattr(h,field)]
            if len(set(values)) != len(values):
                raise ValueError('Гипотезы должны отличаться: '+field)
        return self


class ProviderProfile(BaseModel):
    model_config=ConfigDict(extra='forbid')
    company: str|None=None
    kind: Literal['company','individual','talent']='company'
    skills: list[str]=Field(default_factory=list,max_length=30)
    industries: list[str]=Field(default_factory=list,max_length=20)
    products: list[str]=Field(default_factory=list,max_length=20)
    evidence: list[str]=Field(default_factory=list,max_length=20)
    competencies: list[Competency]=Field(default_factory=list,max_length=30)
    offerings: list[Offering]=Field(default_factory=list,max_length=20)
    evidence_claims: list[EvidenceClaim]=Field(default_factory=list,max_length=20)
    delivery_days: int|None=Field(default=None,ge=1,le=3650)
    implementation_min_rub: int|None=Field(default=None,ge=0,le=1000000000)
    declared_controls: list[Label]=Field(default_factory=list,max_length=30)
    limitations: str|None=None
    price_min_rub: int|None=Field(default=None,ge=0,le=1000000000)
    available_days: int|None=Field(default=None,ge=0,le=3650)
    free_poc: bool=False
InvoiceField = Literal['number','date','supplier','buyer','total','currency']
INVOICE_FIELDS = ['number','date','supplier','buyer','total','currency']


class InvoiceConfig(StructuredEntry):
    template: Literal['text_invoice_v1']='text_invoice_v1'
    title: Label='Текстовые накладные'
    fields: list[InvoiceField]=Field(default_factory=lambda: INVOICE_FIELDS.copy(),min_length=1,max_length=6)
    labels: dict[InvoiceField,Label]=Field(default_factory=dict,max_length=6)

    @model_validator(mode='after')
    def validate_fields(self):
        if len(set(self.fields)) != len(self.fields) or not set(self.labels).issubset(self.fields):
            raise ValueError('Выберите уникальные поля и подписи только для выбранных полей')
        return self


class AcquisitionConfig(StructuredEntry):
    template: Literal['acquisition_v1']
    title: Label='Заявки и каналы привлечения'


SandboxConfig = InvoiceConfig | AcquisitionConfig


class SandboxCreate(StructuredEntry):
    project_version: int=Field(ge=1,strict=True)
    config: SandboxConfig=Field(default_factory=InvoiceConfig)


class SandboxRevision(StructuredEntry):
    base_version: int=Field(ge=1,strict=True)
    config: SandboxConfig


class InvoiceExtract(StructuredEntry):
    version: int=Field(ge=1,strict=True)
    request_id: UUID4
    text: str=Field(min_length=1,max_length=12000)
    synthetic_ack: Literal[True]


class InvoiceReview(StructuredEntry):
    values: dict[InvoiceField,Label|None]=Field(min_length=1,max_length=6)


class SandboxGrant(StructuredEntry):
    provider_id: Label
    hours: int=Field(ge=1,le=168,strict=True)


class SandboxFeedback(StructuredEntry):
    text: Description


class FollowUpQuestion(StructuredEntry):
    question: Label
    options: list[Label]=Field(min_length=2,max_length=5)

    @model_validator(mode='after')
    def distinct_options(self):
        if len({option.casefold() for option in self.options}) != len(self.options):
            raise ValueError('Варианты ответа должны различаться')
        return self


class AIResponse(BaseModel):
    model_config=ConfigDict(extra='forbid')
    reply: str=Field(min_length=1,max_length=12000)
    conversation_summary: str | None = Field(default=None, min_length=1, max_length=4000)
    passport: Passport|None=None
    provider: ProviderProfile|None=None
    prototype_config: InvoiceConfig|None=None
    follow_up: FollowUpQuestion|None=None
    clarification: DiagnosticClarification|None=None

    @model_validator(mode='after')
    def customer_draft_only(self):
        if self.passport is not None:
            p = self.passport
            if p.decision is not None or p.legacy_hypotheses:
                raise ValueError('AI не подтверждает паспорт и не создаёт устаревшие гипотезы')
            if p.hypotheses and len(p.hypotheses) != 4:
                raise ValueError('Нужны четыре гипотезы')
            required = ('action','expected_effect','basis','risk','applicability','sample',
                        'comparison','measurement','success','falsification','probability_reason')
            if any(not all(getattr(h,field) for field in required) or
                   hypothesis_identity(h.success) == hypothesis_identity(h.falsification) or
                   any(not ref.relevance for ref in h.source_refs) for h in p.hypotheses):
                raise ValueError('Гипотезы AI должны содержать полные планы проверки и опровержения')
            if any(h.cost_rub is not None or h.duration_days is not None for h in p.hypotheses):
                raise ValueError('AI не оценивает стоимость и срок конкретных гипотез без проверенного предложения')
        return self


class Invite(BaseModel):
    project_id:str
    provider_id:str
    version: int|None=Field(default=None,ge=1)
    priority: Literal['balanced','price','experience','speed']='balanced'
    share_diagnostic: bool = False


class MatchRequest(BaseModel):
    priority: Literal['balanced','price','experience','speed']='balanced'
    version: int=Field(ge=1)


class ProjectRevision(BaseModel):
    version: int=Field(ge=1)


class HypothesisConfirmation(StructuredEntry):
    hypothesis_id: HypothesisId
    acknowledged: Literal[True]

    @model_validator(mode='before')
    @classmethod
    def explicit_ack(cls, data):
        if isinstance(data, dict) and data.get('acknowledged') is not True:
            raise ValueError('Необходимо явное подтверждение')
        return data


class ProjectPublication(ProjectRevision):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str=Field(min_length=1,max_length=120)
    summary: str=Field(min_length=1,max_length=1200)


class DealConsent(BaseModel):
    consent_id: str=Field(min_length=1,max_length=36)


class PublicationConsent(ProjectRevision):
    publication_id: str=Field(pattern=r'^[0-9a-f]{64}$')


class DealTerms(StructuredEntry):
    scope: Description
    price_rub: int=Field(ge=0,le=1000000000,strict=True)
    duration_days: int=Field(ge=1,le=3650,strict=True)
    data_policy: Description
    data_mode: Literal['synthetic','deidentified']|None = None
    usage_rights: Description
    acceptance: Description
    metrics: list[Metric]=Field(min_length=1,max_length=10)

    @model_validator(mode='after')
    def require_measurable_metrics(self):
        for metric in self.metrics:
            if any(value is None for value in (metric.unit,metric.target,metric.operator,metric.method,metric.source)):
                raise ValueError(f'Заполните единицу, сравнение, цель, метод и источник KPI «{metric.name}»')
        return self


class DealTermsUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    base_version: int=Field(ge=0,strict=True)
    terms: DealTerms


class TermsApproval(StructuredEntry):
    terms_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    acknowledged: Literal[True]

    @model_validator(mode='before')
    @classmethod
    def require_explicit_action(cls, body):
        if isinstance(body, dict) and body.get('acknowledged') is not True:
            raise ValueError('Подтвердите эту редакцию явно')
        return body


class PilotStart(StructuredEntry):
    terms_version: int=Field(ge=1,strict=True)

EVIDENCE_FILE_LIMIT = 2 * 1024 * 1024
EVIDENCE_BASE64_LIMIT = 4 * ((EVIDENCE_FILE_LIMIT + 2) // 3)


class PilotEvidenceFile(StructuredEntry):
    name: Label
    media_type: Literal['text/plain','application/pdf']
    file_base64: str=Field(min_length=1,max_length=EVIDENCE_BASE64_LIMIT)
    synthetic_ack: Literal[True]


class PilotMeasurement(StructuredEntry):
    metric_index: int=Field(ge=0,lt=10,strict=True)
    measured_value: float
    basis: Literal['measured','simulated']
    evidence: Description
    attachment: PilotEvidenceFile|None = None


class PilotSubmission(StructuredEntry):
    base_revision: int=Field(ge=0,strict=True)
    summary: Description
    measurements: list[PilotMeasurement]=Field(min_length=1,max_length=10)


class PilotReview(StructuredEntry):
    submission_id: str=Field(min_length=1,max_length=36)
    decision: Literal['accept','changes','reject']
    comment: Description
    evidence_reviewed: bool=False
    criterion_judgments: dict[str, Literal['pass','fail','not_measured','not_applicable']]|None = Field(
        default=None, max_length=10,
    )
