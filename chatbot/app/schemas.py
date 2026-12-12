from typing import Annotated, Literal

from pydantic import UUID4, BaseModel, ConfigDict, Field, model_validator


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=12000)
    request_id: UUID4 | None = None


Label = Annotated[str, Field(min_length=1, max_length=160)]
Description = Annotated[str, Field(min_length=1, max_length=1000)]


class StructuredEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Requirement(StructuredEntry):
    title: Label
    category: Literal["functional", "integration", "security", "operational"]
    priority: Literal["must", "should", "could"] | None = None
    acceptance: Description | None = None
    capability: Label | None = None
    minimum_level: int | None = Field(default=None, ge=0, le=4, strict=True)

    @model_validator(mode="after")
    def validate_minimum_level(self):
        if self.minimum_level is not None and (self.category != "functional" or self.capability is None):
            raise ValueError(
                "Минимальный уровень указывается для функционального требования с тегом навыка"
            )
        return self


class Metric(StructuredEntry):
    name: Label
    unit: Label | None = None
    baseline: float | None = None
    target: float | None = None
    operator: Literal["lte", "gte", "eq"] | None = None
    method: Description | None = None
    source: Description | None = None


class Competency(StructuredEntry):
    name: Label
    level: int | None = Field(default=None, ge=0, le=4, strict=True)
    example: Description | None = None


class Offering(StructuredEntry):
    name: Label
    maturity: Literal["prototype", "pilot", "production"] | None = None
    integrations: list[Label] = Field(default_factory=list, max_length=10)


class EvidenceClaim(StructuredEntry):
    title: Label
    kind: Literal["portfolio", "repository", "demo", "case", "training"]
    reference: Description | None = None
    outcome: Description | None = None


class Passport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    industry: str | None = None
    process: str | None = None
    pain: str | None = None
    baseline: str | None = None
    goal: str | None = None
    kpi: list[str] = Field(default_factory=list, max_length=10)
    metrics: list[Metric] = Field(default_factory=list, max_length=10)
    requirements: list[Requirement] = Field(default_factory=list, max_length=20)
    scale: Description | None = None
    impact: Description | None = None
    decision_process: Description | None = None
    data: str | None = None
    constraints: str | None = None
    budget_rub: int | None = Field(default=None, ge=0, le=1000000000)
    deadline_days: int | None = Field(default=None, ge=1, le=3650)
    skills: list[str] = Field(default_factory=list, max_length=20)
    hypotheses: list[str] = Field(default_factory=list, max_length=5)
    route: Literal["buy", "adapt", "build", "non_ai", "unknown"] = "unknown"


class ProviderProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company: str | None = None
    kind: Literal["company", "individual", "talent"] = "company"
    skills: list[str] = Field(default_factory=list, max_length=30)
    industries: list[str] = Field(default_factory=list, max_length=20)
    products: list[str] = Field(default_factory=list, max_length=20)
    evidence: list[str] = Field(default_factory=list, max_length=20)
    competencies: list[Competency] = Field(default_factory=list, max_length=30)
    offerings: list[Offering] = Field(default_factory=list, max_length=20)
    evidence_claims: list[EvidenceClaim] = Field(default_factory=list, max_length=20)
    delivery_days: int | None = Field(default=None, ge=1, le=3650)
    implementation_min_rub: int | None = Field(default=None, ge=0, le=1000000000)
    declared_controls: list[Label] = Field(default_factory=list, max_length=30)
    limitations: str | None = None
    price_min_rub: int | None = Field(default=None, ge=0, le=1000000000)
    available_days: int | None = Field(default=None, ge=0, le=3650)
    free_poc: bool = False


InvoiceField = Literal["number", "date", "supplier", "buyer", "total", "currency"]
INVOICE_FIELDS = ["number", "date", "supplier", "buyer", "total", "currency"]


class InvoiceConfig(StructuredEntry):
    template: Literal["text_invoice_v1"] = "text_invoice_v1"
    title: Label = "Текстовые накладные"
    fields: list[InvoiceField] = Field(
        default_factory=lambda: INVOICE_FIELDS.copy(), min_length=1, max_length=6
    )
    labels: dict[InvoiceField, Label] = Field(default_factory=dict, max_length=6)

    @model_validator(mode="after")
    def validate_fields(self):
        if len(set(self.fields)) != len(self.fields) or not set(self.labels).issubset(self.fields):
            raise ValueError("Выберите уникальные поля и подписи только для выбранных полей")
        return self


class AIResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reply: str = Field(min_length=1, max_length=12000)
    conversation_summary: str | None = Field(default=None, min_length=1, max_length=4000)
    passport: Passport | None = None
    provider: ProviderProfile | None = None
    prototype_config: InvoiceConfig | None = None
