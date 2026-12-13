from typing import Annotated, Literal
from pydantic import BaseModel, Field, ConfigDict, UUID4, model_validator
EmailAddress = Annotated[str, Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')]
AccountPassword = Annotated[str, Field(min_length=12, max_length=128)]


class AgreementChoice(BaseModel):
    agreement_version: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')


class Register(AgreementChoice):
    name: str = Field(min_length=1, max_length=100)
    email: EmailAddress
    password: AccountPassword
    password_confirmation: AccountPassword


class PasswordResetRequest(BaseModel):
    email: EmailAddress


class PasswordResetComplete(BaseModel):
    token: str = Field(pattern=r'^[A-Za-z0-9_-]{43}$')
    email: EmailAddress | None = None
    password: AccountPassword
    password_confirmation: AccountPassword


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


class TestableHypothesis(StructuredEntry):
    title: Label
    expected_effect: Description
    test_method: Description
    success_threshold: Description
    relevance: Literal['high','medium','low'] | None = None
    relevance_reason: Description | None = None
    confidence_percent: int | None = Field(default=None, ge=0, le=100, strict=True)
    confidence_basis: Description | None = None

    @model_validator(mode='after')
    def require_basis_for_estimate(self):
        if self.relevance is not None and not self.relevance_reason:
            raise ValueError('Укажите основание релевантности')
        if self.confidence_percent is not None and not self.confidence_basis:
            raise ValueError('Укажите основание оценки вероятности')
        return self


class HypothesisSelection(StructuredEntry):
    version: int = Field(ge=1, strict=True)
    number: int = Field(ge=1, le=5, strict=True)


class Passport(BaseModel):
    model_config=ConfigDict(extra='forbid')
    industry: str|None=None
    process: str|None=None
    pain: str|None=None
    baseline: str|None=None
    goal: str|None=None
    success_check: Description|None=None
    kpi: list[str]=Field(default_factory=list,max_length=10)
    metrics: list[Metric]=Field(default_factory=list,max_length=10)
    requirements: list[Requirement]=Field(default_factory=list,max_length=20)
    scale: Description|None=None
    impact: Description|None=None
    decision_process: Description|None=None
    data: str|None=None
    constraints: str|None=None
    budget_rub: int|None=Field(default=None,ge=0,le=1000000000)
    deadline_days: int|None=Field(default=None,ge=1,le=3650)
    skills: list[str]=Field(default_factory=list,max_length=20)
    hypotheses: list[str]=Field(default_factory=list,max_length=5)
    testable_hypotheses: list[TestableHypothesis] = Field(default_factory=list, max_length=5)
    selected_hypothesis: int | None = Field(default=None, ge=1, le=5)
    route: Literal['buy','adapt','build','non_ai','unknown']='unknown'
class ProviderProfile(BaseModel):
    model_config=ConfigDict(extra='forbid')
    company: str|None=None
    website_url: str | None = Field(default=None, max_length=2048, pattern=r'^https://[^\s]+$')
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
    intake_question: str|None=Field(default=None,max_length=250)
    conversation_summary: str | None = Field(default=None, min_length=1, max_length=4000)
    passport: Passport|None=None
    provider: ProviderProfile|None=None
    prototype_config: InvoiceConfig|None=None
    follow_up: FollowUpQuestion|None=None
class Invite(BaseModel):
    project_id:str
    provider_id:str
    version: int|None=Field(default=None,ge=1)
    priority: Literal['balanced','price','experience','speed']='balanced'
    share_diagnostic: bool = False


class MatchRequest(BaseModel):
    candidate_id: str | None = Field(default=None, max_length=128)
    priority: Literal['balanced','price','experience','speed']='balanced'
    version: int=Field(ge=1)


class ProjectRevision(BaseModel):
    version: int=Field(ge=1)


class ProjectPublication(ProjectRevision):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str=Field(min_length=1,max_length=120)
    summary: str=Field(min_length=1,max_length=1200)


class PreparedConfirmation(BaseModel):
    version: int | None = None
    share_history: bool = False


class DealConsent(BaseModel):
    share_history: bool = False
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
                raise ValueError(f'Укажите цель и способ проверки показателя «{metric.name}», включая единицу измерения и источник')
        return self


class DealTermsUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    base_version: int=Field(ge=0,strict=True)
    terms: DealTerms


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


class ProviderSiteRequest(StructuredEntry):
    url: str = Field(min_length=10, max_length=2048)


class ProviderSiteConfirm(StructuredEntry):
    revision: UUID4
    use_company: bool = True
    use_logo: bool = False


class DealRating(StructuredEntry):
    score: int = Field(ge=1, le=5, strict=True)


class DisputeRequest(StructuredEntry):
    reason: Description


class SettlementRequest(StructuredEntry):
    terms_version: int = Field(ge=1, strict=True)


class SettlementUpdate(StructuredEntry):
    action: Literal['checkout', 'funded', 'released', 'refunded', 'cancelled']
    terms_version: int = Field(ge=1, strict=True)
    reference: Label
    note: Description
    checkout_url: str | None = Field(default=None, max_length=2048)
    amount_rub: int | None = Field(default=None, ge=1, strict=True)
