"""Recovery checkpoint and result contracts without replay implementation."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from quant_core.paper.errors import ValidationError
from quant_core.paper.types import (
    AccountId,
    Diagnostic,
    EventId,
    StrategyRunId,
    validate_identifier,
    validate_utc_datetime,
)


class RecoveryStatus(StrEnum):
    """Recovery result categories for a future state-only adapter."""

    RESTORED = "restored"
    PAUSED = "paused"
    RECONCILIATION_REQUIRED = "reconciliation_required"


@dataclass(frozen=True, slots=True)
class RuntimeCheckpoint:
    """Approved TD-P5-033 checkpoint identity and watermark fields."""

    account_id: AccountId
    account_version: int
    strategy_run_id: StrategyRunId
    strategy_version: str
    last_event_id: EventId
    source_sequence: int
    available_watermark: datetime
    processing_watermark: datetime
    session_id: str
    context_hash: str
    checkpoint_version: str

    def __post_init__(self) -> None:
        """Validate checkpoint identity, versions, and UTC watermarks."""

        for field_name, value in (
            ("account_id", self.account_id),
            ("strategy_run_id", self.strategy_run_id),
            ("strategy_version", self.strategy_version),
            ("last_event_id", self.last_event_id),
            ("session_id", self.session_id),
            ("context_hash", self.context_hash),
            ("checkpoint_version", self.checkpoint_version),
        ):
            validate_identifier(value, field_name)
        if not isinstance(self.account_version, int):
            raise ValidationError("account_version must be an integer")
        if isinstance(self.account_version, bool) or self.account_version < 0:
            raise ValidationError("account_version must be a non-negative integer")
        if not isinstance(self.source_sequence, int):
            raise ValidationError("source_sequence must be an integer")
        if isinstance(self.source_sequence, bool) or self.source_sequence < 0:
            raise ValidationError("source_sequence must be a non-negative integer")
        validate_utc_datetime(self.available_watermark, "available_watermark")
        validate_utc_datetime(self.processing_watermark, "processing_watermark")
        if self.available_watermark > self.processing_watermark:
            raise ValidationError("available_watermark must not be after processing_watermark")


@dataclass(frozen=True, slots=True)
class RecoveryResult:
    """Immutable state-recovery outcome envelope."""

    status: RecoveryStatus
    diagnostic: Diagnostic | None = None
