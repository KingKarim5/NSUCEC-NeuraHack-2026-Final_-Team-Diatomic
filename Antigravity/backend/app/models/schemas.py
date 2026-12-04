"""Strict Pydantic v2 models matching Data_Pack/schemas/*.schema.json."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

DataQualityFlag = Literal["ok", "estimated", "stale", "interpolated", "billing_batch"]
ChannelType = Literal["app", "call_center", "social", "ward_booth"]
LanguageType = Literal["bn", "en", "mixed"]
WorkOrderType = Literal["suspected_leak", "meter_audit", "pressure_survey", "illegal_connection_review"]
WorkOrderStatus = Literal["open", "assigned", "in_progress", "closed", "escalated"]
PriorityHint = Literal["low", "medium", "high"]
SeverityLevel = Literal["low", "medium", "high"]
FeedStatus = Literal["live", "stale", "offline"]
GlobalIngestStatus = Literal["ok", "degraded", "down"]
SiteType = Literal["school", "clinic", "hospital", "other"]
CrewType = Literal["acoustic_survey", "excavation_repair", "pressure_survey", "meter_audit"]
ShiftType = Literal["day", "night"]
CrewStatus = Literal["available", "busy", "off_shift"]


def normalize_nullable(value: Any) -> Any:
    """Convert empty strings and literal 'null' (case-insensitive) to None."""
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "" or stripped.lower() == "null":
            return None
        return stripped
    return value


def parse_iso_utc(value: Any) -> str:
    """Strictly parse an ISO-8601 date-time string and return canonical UTC Z format."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp must be a non-empty ISO-8601 string")
    raw = value.strip()
    if "T" not in raw and " " not in raw:
        raise ValueError(f"Invalid ISO-8601 date-time: {raw!r}")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 date-time: {raw!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_optional_iso_utc(value: Any) -> str | None:
    cleaned = normalize_nullable(value)
    if cleaned is None:
        return None
    return parse_iso_utc(cleaned)


def parse_pipe_list(value: Any) -> list[str]:
    """Normalize a pipe-separated CSV string or JSON array into a non-empty list of tokens."""
    if isinstance(value, list):
        tokens = [str(v).strip() for v in value if str(v).strip()]
    elif isinstance(value, str):
        tokens = [t.strip() for t in value.split("|") if t.strip()]
    else:
        raise ValueError(f"Expected pipe-separated string or list, got {type(value).__name__}")
    if not tokens:
        raise ValueError("Expected at least one token")
    return tokens


class StrictModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")


class DmaMasterRecord(StrictModel):
    dma_id: str = Field(..., pattern=r"^DMA-[A-Z]{3}-[0-9]{3}$")
    name: str = Field(..., min_length=1)
    zone_code: str = Field(..., min_length=1)
    centroid_lat: float
    centroid_lon: float
    population_est: int | None = Field(default=None, ge=0)
    pipe_km_est: float | None = Field(default=None, ge=0)
    parent_dma_id: str | None = None

    @field_validator("population_est", "pipe_km_est", "parent_dma_id", mode="before")
    @classmethod
    def _clean_nulls(cls, v: Any) -> Any:
        return normalize_nullable(v)


class DmaMetricRecord(StrictModel):
    dma_id: str = Field(..., min_length=1)
    ts: str
    metered_consumption_kl: float = Field(..., ge=0)
    night_flow_kl_h: float = Field(..., ge=0)
    inflow_kl: float | None = Field(default=None, ge=0)
    data_quality_flags: list[DataQualityFlag] = Field(..., min_length=1)
    ground_truth_tag: str | None = None
    is_synthetic_extension: bool = False

    @field_validator("dma_id", mode="before")
    @classmethod
    def _clean_dma_id(cls, v: Any) -> Any:
        cleaned = normalize_nullable(v)
        if cleaned is None:
            raise ValueError("dma_id is required and cannot be empty")
        return cleaned

    @field_validator("ts", mode="before")
    @classmethod
    def _validate_ts(cls, v: Any) -> str:
        return parse_iso_utc(v)

    @field_validator("inflow_kl", "ground_truth_tag", mode="before")
    @classmethod
    def _clean_optional(cls, v: Any) -> Any:
        return normalize_nullable(v)

    @field_validator("data_quality_flags", mode="before")
    @classmethod
    def _parse_flags(cls, v: Any) -> list[str]:
        return parse_pipe_list(v)

    @field_validator("is_synthetic_extension", mode="before")
    @classmethod
    def _parse_bool(cls, v: Any) -> bool:
        if isinstance(v, bool):
            return v
        if v is None or v == "":
            return False
        if isinstance(v, str):
            low = v.strip().lower()
            if low in ("true", "1", "yes"):
                return True
            if low in ("false", "0", "no"):
                return False
        if isinstance(v, (int, float)) and v in (0, 1):
            return bool(v)
        raise ValueError(f"Invalid boolean for is_synthetic_extension: {v!r}")


class CitizenReportRecord(StrictModel):
    report_id: str = Field(..., min_length=1)
    ts: str
    channel: ChannelType
    text: str = Field(..., min_length=1, max_length=2000)
    language: LanguageType
    landmark: str | None = None
    dma_id_hint: str | None = None
    lat: float | None = None
    lon: float | None = None
    duplicate_of: str | None = None

    @field_validator("ts", mode="before")
    @classmethod
    def _validate_ts(cls, v: Any) -> str:
        return parse_iso_utc(v)

    @field_validator("landmark", "dma_id_hint", "lat", "lon", "duplicate_of", mode="before")
    @classmethod
    def _clean_optional(cls, v: Any) -> Any:
        return normalize_nullable(v)


class WorkOrderRecord(StrictModel):
    wo_id: str = Field(..., min_length=1)
    dma_id: str = Field(..., min_length=1)
    opened_at: str
    type: WorkOrderType
    status: WorkOrderStatus
    priority_hint: PriorityHint | None = None
    sla_hours_remaining: float | None = None
    assignee_role: str | None = None
    closed_at: str | None = None
    resolution_code: str | None = None
    notes: str | None = None

    @field_validator("opened_at", mode="before")
    @classmethod
    def _validate_opened_at(cls, v: Any) -> str:
        return parse_iso_utc(v)

    @field_validator("closed_at", mode="before")
    @classmethod
    def _validate_closed_at(cls, v: Any) -> str | None:
        return parse_optional_iso_utc(v)

    @field_validator(
        "priority_hint",
        "sla_hours_remaining",
        "assignee_role",
        "resolution_code",
        "notes",
        mode="before",
    )
    @classmethod
    def _clean_optional(cls, v: Any) -> Any:
        return normalize_nullable(v)


class WorkOrderUpdateRecord(StrictModel):
    wo_id: str = Field(..., min_length=1)
    status: WorkOrderStatus
    closed_at: str | None = None
    resolution_code: str | None = None
    notes: str | None = None

    @field_validator("closed_at", mode="before")
    @classmethod
    def _validate_closed_at(cls, v: Any) -> str | None:
        return parse_optional_iso_utc(v)

    @field_validator("resolution_code", "notes", mode="before")
    @classmethod
    def _clean_optional(cls, v: Any) -> Any:
        return normalize_nullable(v)


class PressureEventRecord(StrictModel):
    event_id: str = Field(..., min_length=1)
    dma_id: str = Field(..., min_length=1)
    ts_start: str
    ts_end: str | None = None
    severity: SeverityLevel
    pressure_kpa: float
    sensor_id: str | None = None
    feed_status: FeedStatus | None = None

    @field_validator("ts_start", mode="before")
    @classmethod
    def _validate_ts_start(cls, v: Any) -> str:
        return parse_iso_utc(v)

    @field_validator("ts_end", mode="before")
    @classmethod
    def _validate_ts_end(cls, v: Any) -> str | None:
        return parse_optional_iso_utc(v)

    @field_validator("sensor_id", "feed_status", mode="before")
    @classmethod
    def _clean_optional(cls, v: Any) -> Any:
        return normalize_nullable(v)


class CriticalSiteRecord(StrictModel):
    site_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    site_type: SiteType
    dma_id: str = Field(..., min_length=1)
    lat: float
    lon: float


class CrewRecord(StrictModel):
    crew_id: str = Field(..., min_length=1)
    crew_name: str = Field(..., min_length=1)
    crew_type: CrewType
    assignee_role: str | None = None
    shift: ShiftType
    shift_start: str
    shift_end: str
    status: CrewStatus
    base_zone_code: str | None = None
    max_jobs_per_shift: int | None = Field(default=None, ge=1)

    @field_validator("shift_start", "shift_end", mode="before")
    @classmethod
    def _validate_shift_ts(cls, v: Any) -> str:
        return parse_iso_utc(v)

    @field_validator("assignee_role", "base_zone_code", "max_jobs_per_shift", mode="before")
    @classmethod
    def _clean_optional(cls, v: Any) -> Any:
        return normalize_nullable(v)


class LandmarkGazetteerRecord(StrictModel):
    landmark_id: str = Field(..., min_length=1)
    landmark: str = Field(..., min_length=1)
    aliases: list[str] = Field(..., min_length=1)
    dma_id: str = Field(..., pattern=r"^DMA-[A-Z]{3}-[0-9]{3}$")
    lat: float
    lon: float

    @field_validator("aliases", mode="before")
    @classmethod
    def _parse_aliases(cls, v: Any) -> list[str]:
        return parse_pipe_list(v)


class SensorFeedStatusItem(StrictModel):
    sensor_id: str = Field(..., min_length=1)
    dma_id: str = Field(..., min_length=1)
    feed_status: FeedStatus
    last_live_at: str

    @field_validator("last_live_at", mode="before")
    @classmethod
    def _validate_last_live(cls, v: Any) -> str:
        return parse_iso_utc(v)


class DmaMetricFlagOverlay(StrictModel):
    dma_id: str = Field(..., min_length=1)
    ts: str
    data_quality_flags: list[DataQualityFlag] = Field(..., min_length=1)

    @field_validator("ts", mode="before")
    @classmethod
    def _validate_ts(cls, v: Any) -> str:
        return parse_iso_utc(v)


class PressureFeedStatusPayload(StrictModel):
    global_ingest_status: GlobalIngestStatus
    sensors: list[SensorFeedStatusItem]
    dma_metric_overlay: list[DmaMetricFlagOverlay]
