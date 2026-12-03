"""Typed status enums and frozen records shared across Sunrei collectors."""

from dataclasses import dataclass
from enum import StrEnum


class VideoStatus(StrEnum):
    PENDING = "PENDING"
    FAILED = "FAILED"
    REVIEW_PENDING = "REVIEW_PENDING"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"


class PostStatus(StrEnum):
    PENDING = "PENDING"
    FAILED = "FAILED"
    REVIEW_PENDING = "REVIEW_PENDING"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"


class ReviewStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUPERSEDED = "SUPERSEDED"


class Promotion(StrEnum):
    NONE = "NONE"
    DISCLOSED_AD = "DISCLOSED_AD"
    SELF_PROMOTION = "SELF_PROMOTION"


class GeocodeStatus(StrEnum):
    MATCHED = "MATCHED"
    NAME_MISMATCH = "NAME_MISMATCH"
    NOT_FOUND = "NOT_FOUND"
    NOT_SEARCHED = "NOT_SEARCHED"


@dataclass(frozen=True)
class EvidenceItem:
    source: str
    quote: str
    start_seconds: float | None = None

    def to_api_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "quote": self.quote,
            "startSeconds": self.start_seconds,
        }


@dataclass(frozen=True)
class GeocodedPlace:
    name: str
    address: str
    latitude: float
    longitude: float
    google_maps_id: str

    def to_api_dict(self) -> dict[str, object]:
        return {
            "name": self.name[:128],
            "address": self.address[:255],
            "latitude": self.latitude,
            "longitude": self.longitude,
            "googleMapsId": self.google_maps_id,
        }
