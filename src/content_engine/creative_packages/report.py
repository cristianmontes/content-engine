"""Deterministic reports and configurable validation policy."""

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    PositiveFloat,
    PositiveInt,
)
from pydantic.alias_generators import to_camel

type Severity = Literal["ERROR", "REVIEW", "WARNING", "INFO"]
type Status = Literal["VALID", "INVALID", "REVIEW"]
type Check = Literal["PASS", "FAIL", "UNAVAILABLE", "NOT_RUN", "NOT_APPLICABLE"]
type Mode = Literal["inspect", "validate"]


class Limits(BaseModel):
    """Budgets for one local validation, in bytes unless otherwise specified."""

    model_config = ConfigDict(
        strict=True, extra="forbid", frozen=True, allow_inf_nan=False
    )
    source_bytes: PositiveInt = 128 << 20
    entries: PositiveInt = 128
    total_bytes: PositiveInt = 128 << 20
    image_bytes: PositiveInt = 16 << 20
    json_bytes: PositiveInt = 2 << 20
    total_json_bytes: PositiveInt = 8 << 20
    ratio: PositiveFloat = 100.0
    directory_bytes: PositiveInt = 65536
    depth: PositiveInt = 48
    json_nodes: PositiveInt = 50000
    dimension: PositiveInt = 8192
    pixels: PositiveInt = 16000000
    decode_seconds: PositiveFloat = 10.0


class VisualProfile(BaseModel):
    """Editorial output geometry, separate from safety limits."""

    model_config = ConfigDict(
        strict=True, extra="forbid", frozen=True, allow_inf_nan=False
    )
    target_width: PositiveInt = 1080
    target_height: PositiveInt = 1920
    minimum_width: PositiveInt = 864
    minimum_height: PositiveInt = 1536
    max_upscale: PositiveFloat = 1.25
    max_deviation: NonNegativeFloat = 0.01
    max_crop: NonNegativeFloat = 0.01


class Result(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
        allow_inf_nan=False,
    )


class Finding(Result):
    code: str
    severity: Severity
    message: str
    document: str | None = None
    field: str | None = None
    identifier: str | None = None


class Member(Result):
    path: str
    size_bytes: int
    compressed_bytes: int
    method: int
    sha256: str
    integrity: Check = "NOT_RUN"


class Image(Result):
    path: str
    sha256: str
    header: Check = "NOT_RUN"
    decode: Check = "NOT_RUN"
    width: int | None = None
    height: int | None = None
    color_type: int | None = None
    bit_depth: int | None = None
    aspect_ratio: float | None = None
    upscale_factor: float | None = None
    relative_deviation: float | None = None
    cover_crop_fraction: float | None = None
    profile_pass: bool | None = None


class Editorial(Result):
    language: str
    declared_words: int
    words: int
    budget: int
    estimated_wpm: float
    target_seconds: int
    suggested_seconds: float
    scenes: int
    shortest_seconds: float
    longest_seconds: float
    without_characters: int
    longest_without_characters: int
    first_with_character: int | None


class ExternalReference(Result):
    id: str
    sha256: str
    verification: Check = "UNAVAILABLE"


class Checks(Result):
    archive: Check = "NOT_RUN"
    documents: Check = "NOT_RUN"
    manifest: Check = "NOT_RUN"
    semantics: Check = "NOT_RUN"
    headers: Check = "NOT_RUN"
    decoding: Check = "NOT_RUN"
    external_references: Check = "NOT_APPLICABLE"


class Summary(Result):
    documents: int = 0
    images: int = 0
    decoded: int = 0
    errors: int = 0
    reviews: int = 0
    warnings: int = 0
    info: int = 0


class PackageReport(Result):
    """Only aggregate facts, validated identifiers and sanitized diagnostics."""

    schema_version: Literal["1.0"] = "1.0"
    mode: Mode
    depth: Literal["headers", "full"]
    status: Status = "INVALID"
    archive_bytes: int | None = None
    archive_sha256: str | None = None
    content_fingerprint: str | None = None
    root: str | None = None
    episode_id: str | None = None
    package_type: str | None = None
    versions: dict[str, str] = Field(default_factory=dict)
    variants: list[str] = Field(default_factory=list)
    inventory: list[Member] = Field(default_factory=list)
    images: list[Image] = Field(default_factory=list)
    external_references: list[ExternalReference] = Field(default_factory=list)
    editorial: Editorial | None = None
    checks: Checks = Field(default_factory=Checks)
    summary: Summary = Field(default_factory=Summary)
    findings: list[Finding] = Field(default_factory=list)

    def add(
        self,
        code: str,
        message: str,
        document: str | None = None,
        field: str | None = None,
        identifier: str | None = None,
        *,
        severity: Severity = "ERROR",
    ) -> None:
        """Record a stable code without copying input text."""
        self.findings.append(
            Finding(
                code=code,
                severity=severity,
                message=message,
                document=document,
                field=field,
                identifier=identifier,
            )
        )

    def finish(self) -> None:
        """Aggregate results in reproducible order."""
        self.findings.sort(
            key=lambda x: (x.document or "", x.field or "", x.code, x.identifier or "")
        )
        levels = [x.severity for x in self.findings]
        self.status = (
            "INVALID"
            if "ERROR" in levels
            else "REVIEW"
            if "REVIEW" in levels
            else "VALID"
        )
        self.summary = Summary(
            documents=sum(x.path.endswith(".json") for x in self.inventory),
            images=len(self.images),
            decoded=sum(x.decode == "PASS" for x in self.images),
            errors=levels.count("ERROR"),
            reviews=levels.count("REVIEW"),
            warnings=levels.count("WARNING"),
            info=levels.count("INFO"),
        )
