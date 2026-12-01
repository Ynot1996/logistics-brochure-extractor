"""Data contracts.

`AssetExtraction` is what the LLM must return: values *as stated in the document*,
plus the verbatim quote each value came from. Normalisation (unit conversion, FX,
derived metrics) happens later in deterministic Python, never inside the LLM.
"""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    field: str = Field(description="Name of the extracted field this quote supports, e.g. 'total_area'.")
    quote: str = Field(description="Short verbatim quote copied exactly from the document.")


class TenancyLine(BaseModel):
    tenant: str = Field(description="Tenant name as in the tenancy schedule, or 'Vacant' for vacant units.")
    area_value: Optional[float] = Field(None, description="Area of this line, same unit as total_area_unit.")
    annual_rent: Optional[float] = Field(None, description="Annual rent of this line as stated, null if vacant.")


class AssetExtraction(BaseModel):
    asset_name: Optional[str] = Field(None, description="Marketing name of the asset/building.")
    street_address: Optional[str] = None
    city: Optional[str] = Field(None, description="Town or city. Use the commonly known market city if the "
                                                  "commune is a suburb, e.g. 'Paris' for Roissy-en-France.")
    postcode: Optional[str] = None
    country: Optional[str] = Field(None, description="Country name in English.")

    total_area_value: Optional[float] = Field(None, description="Total lettable / gross internal area as a number, "
                                                                "exactly as stated (no conversion).")
    total_area_unit: Optional[Literal["sqm", "sqft"]] = Field(None, description="Unit of total_area_value.")
    area_basis: Optional[str] = Field(None, description="Measurement basis as stated, e.g. GIA, GLA, lettable.")

    passing_rent_amount: Optional[float] = Field(None, description="Current contracted (passing) rent for the whole "
                                                                   "asset, as stated. NOT asking price, ERV or price guidance.")
    rent_period: Optional[Literal["year", "quarter", "month"]] = Field(None, description="Period that "
                                                                                       "passing_rent_amount covers.")
    rent_currency: Optional[Literal["EUR", "GBP", "PLN", "SEK", "DKK", "CZK", "CHF"]] = None

    asking_price: Optional[float] = Field(None, description="Quoted price for the asset as a number, e.g. "
                                                            "41500000 for 'offers in excess of £41.5m'. Null if not stated.")
    price_currency: Optional[Literal["EUR", "GBP", "PLN", "SEK", "DKK", "CZK", "CHF"]] = None
    price_basis: Optional[Literal["offers in excess of", "asking price", "guide price", "price on application"]] = \
        Field(None, description="How the price is quoted. 'price on application' when no figure is given.")
    stated_niy_pct: Optional[float] = Field(None, description="Net initial yield in % exactly as stated in the "
                                                              "document (e.g. 5.25). Do not calculate it.")

    vacancy_rate_pct: Optional[float] = Field(None, description="Vacancy as % of area (0-100). "
                                                                "Derive as 100 - occupancy if only occupancy is stated.")
    main_tenants: List[str] = Field(default_factory=list, description="Tenant names. For undisclosed tenants use "
                                                                       "a short description in brackets, e.g. '[Undisclosed parcel carrier]'.")
    tenancy_schedule: List[TenancyLine] = Field(default_factory=list, description="Rows of the tenancy schedule "
                                                "table if the document has one (include vacant rows), else empty.")
    esg_rating: Optional[str] = Field(None, description="ESG certifications/ratings as stated, e.g. "
                                                        "'BREEAM Very Good; EPC A'. Null if none is stated.")

    evidence: List[Evidence] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list, description="Ambiguities or conflicts noticed in the document, "
                                                               "e.g. two different area figures.")


Severity = Literal["error", "warning", "info"]


class Flag(BaseModel):
    field: str
    severity: Severity
    message: str


class FieldCheck(BaseModel):
    """Result of tracing one extracted value back to the source document (see verify.py)."""
    field: str
    status: Literal["verified", "derived", "mismatch", "missing", "manual"]
    detail: str = ""
    source: str = ""


class AssetRecord(BaseModel):
    """Normalised, validated row that goes into the database."""
    file_name: str
    file_sha256: str
    method: str
    model: Optional[str] = None
    extracted_at: str

    asset_name: Optional[str] = None
    city: Optional[str] = None
    postcode: Optional[str] = None
    country: Optional[str] = None
    area_sqm: Optional[float] = None
    area_sqft: Optional[float] = None
    area_unit_reported: Optional[str] = None
    passing_rent_annual: Optional[float] = None
    rent_period_reported: Optional[str] = None
    rent_currency: Optional[str] = None
    passing_rent_eur: Optional[float] = None
    rent_eur_per_sqm: Optional[float] = None
    vacancy_rate_pct: Optional[float] = None
    main_tenants: List[str] = Field(default_factory=list)
    esg_rating: Optional[str] = None

    asking_price: Optional[float] = None
    price_currency: Optional[str] = None
    price_basis: Optional[str] = None
    asking_price_eur: Optional[float] = None
    price_eur_per_sqm: Optional[float] = None
    stated_niy_pct: Optional[float] = None
    calculated_niy_pct: Optional[float] = None

    completeness_pct: float = 0.0
    status: Literal["OK", "Needs review"] = "Needs review"
    flags: List[Flag] = Field(default_factory=list)
    evidence: List[Evidence] = Field(default_factory=list)
    field_checks: List[FieldCheck] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)
