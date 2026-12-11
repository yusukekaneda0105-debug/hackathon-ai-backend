import os
from dataclasses import dataclass
from hashlib import sha256
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

DeliveryMethod = Literal["campus_meetup", "campus_box", "shipping"]
MockShippingStatus = Literal["mock_label_created", "mock_in_transit", "mock_delivered"]
DEFAULT_DELIVERY_METHOD = "campus_meetup"
MAX_RATE_YEN = 100_000


class Destination(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    postal_code: str = Field(pattern=r"^[0-9]{7}$")
    address_line: str = Field(min_length=1, max_length=240)


class Parcel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weight_grams: Annotated[int, Field(strict=True, ge=1, le=30_000)]
    length_cm: Annotated[int, Field(strict=True, ge=1, le=200)]
    width_cm: Annotated[int, Field(strict=True, ge=1, le=200)]
    height_cm: Annotated[int, Field(strict=True, ge=1, le=200)]


# Server-owned parcel used by the demo. The API never accepts dimensions.
DEMO_PARCEL = Parcel(weight_grams=1000, length_cm=20, width_cm=10, height_cm=10)


class MockRates(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    base_yen: int = Field(default=300, ge=0, le=MAX_RATE_YEN)
    per_kg_yen: int = Field(default=80, ge=0, le=MAX_RATE_YEN)
    per_20cm_yen: int = Field(default=40, ge=0, le=MAX_RATE_YEN)
    remote_surcharge_yen: int = Field(default=150, ge=0, le=MAX_RATE_YEN)
    confirmation_adjustment_yen: int = Field(default=0, ge=-MAX_RATE_YEN, le=MAX_RATE_YEN)


class ShippingUnavailable(Exception):
    pass


def mock_rates() -> MockRates:
    try:
        return MockRates.model_validate_json(os.getenv("MOCK_SHIPPING_RATES_JSON") or "{}")
    except ValidationError as exc:
        raise ShippingUnavailable from exc


@dataclass(frozen=True)
class ShippingQuote:
    estimated_yen: int
    confirmation_adjustment_yen: int


@dataclass(frozen=True)
class Shipment:
    tracking_number: str
    confirmed_yen: int
    status: MockShippingStatus


class ShippingProvider(Protocol):
    def quote(self, destination: Destination, parcel: Parcel) -> ShippingQuote: ...

    def arrange(
        self, purchase_request_id: int, destination: Destination, parcel: Parcel, quote: ShippingQuote, /
    ) -> Shipment: ...


class MockShippingProvider:
    """Deterministic, local-only shipping calculation. No external side effects."""

    def quote(self, destination: Destination, parcel: Parcel) -> ShippingQuote:
        rates = mock_rates()
        weight_units = (parcel.weight_grams + 999) // 1000
        size_units = (parcel.length_cm + parcel.width_cm + parcel.height_cm + 19) // 20
        # Demo zones only. These ranges do not represent real carrier zones.
        remote = destination.postal_code[:1] in {"0", "9"}
        total = rates.base_yen + weight_units * rates.per_kg_yen + size_units * rates.per_20cm_yen
        if remote:
            total += rates.remote_surcharge_yen
        return ShippingQuote(total, rates.confirmation_adjustment_yen)

    def arrange(
        self, purchase_request_id: int, destination: Destination, parcel: Parcel, quote: ShippingQuote, /
    ) -> Shipment:
        reference = sha256(f"recampus-mock-shipping:{purchase_request_id}".encode()).hexdigest()
        return Shipment(
            tracking_number=f"MOCK-{reference[:16].upper()}",
            confirmed_yen=max(0, quote.estimated_yen + quote.confirmation_adjustment_yen),
            status="mock_label_created",
        )


def get_shipping_provider() -> ShippingProvider:
    return MockShippingProvider()
