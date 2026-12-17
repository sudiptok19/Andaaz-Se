"""
Quantity result schema (playbook §5.3) with the hard rules of §5.5 built in. Every estimator
result passes through here; a rule violation raises instead of reaching the user.
"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

UNCONVERTIBLE = {"handful", "pinch", "qualitative", "none", "unknown"}


class EvidenceRef(BaseModel):
    type: Literal["speech", "video"]
    ref: str
    startMs: int
    excerpt: str


class IngredientQuantity(BaseModel):
    ingredientId: str
    canonicalName: str = Field(min_length=1)
    displayName: str = Field(min_length=1)
    originalExpression: str | None
    quantityStatus: Literal["stated", "estimated", "not_estimated", "conflicted"]
    minQuantity: float | None
    maxQuantity: float | None
    unit: str | None
    confidence: Literal["high", "medium", "low"] | None
    method: str
    quantityClass: str
    evidenceRefs: list[EvidenceRef] = Field(min_length=1)
    assumptions: list[str]
    userFacingNote: str | None = None
    reviewRequired: bool
    startMs: int
    endMs: int
    matchStatus: Literal["matched", "speech_only", "visual_only", "conflicted"]

    @model_validator(mode="after")
    def honest(self) -> "IngredientQuantity":
        has_amount = self.minQuantity is not None or self.maxQuantity is not None or self.unit is not None
        if self.quantityStatus in ("not_estimated", "conflicted"):
            if has_amount or self.confidence is not None:
                raise ValueError(f"{self.quantityStatus} must not carry an amount or confidence")
            return self
        if self.minQuantity is None or self.maxQuantity is None or not self.unit or self.confidence is None:
            raise ValueError("a stated or estimated quantity needs min, max, unit and confidence")
        if not 0 < self.minQuantity <= self.maxQuantity:
            raise ValueError("quantities must be positive and min <= max")
        if self.method == "none":
            raise ValueError("a quantity needs a method")
        if self.quantityStatus == "estimated":
            if self.unit not in ("g", "ml"):
                raise ValueError("estimates are given in g or ml")
            if self.confidence == "high":
                raise ValueError("an estimate is never high confidence")
            if self.quantityClass in UNCONVERTIBLE and not self.method.startswith("family_calibration"):
                raise ValueError(f"a {self.quantityClass} is only estimated from the family's own calibration")
            if not self.assumptions:
                raise ValueError("an estimate must explain its assumptions")
        if self.matchStatus == "visual_only":
            raise ValueError("an ingredient seen only on video cannot carry an amount")
        if self.originalExpression is None and self.quantityStatus == "stated":
            raise ValueError("a stated amount must keep the cook's words")
        return self


class EstimateSet(BaseModel):
    jobId: str
    ingredients: list[IngredientQuantity]
    calibrations: list[dict]
    reviewRequired: bool
