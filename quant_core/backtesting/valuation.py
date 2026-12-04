"""Point-in-time valuation rules and immutable valuation audit records."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from quant_core.backtesting.ledger import (
    FutureValuationPriceError,
    PortfolioSnapshot,
    Position,
    ValuationCompleteness,
    ValuationPrice,
    ValuationPriceType,
)
from quant_core.data.contracts import Instrument


class StalenessPolicy(StrEnum):
    """Rules for a price older than the valuation timestamp."""

    REJECT = "reject"


class DailySamplingPolicy(StrEnum):
    """Supported daily sampling boundary."""

    SESSION_CLOSE = "session_close"


class SessionBoundaryPolicy(StrEnum):
    """Supported exchange-session boundary source."""

    EXPLICIT_CALENDAR_SESSION = "explicit_calendar_session"


class ValuationDiagnosticReason(StrEnum):
    """Stable reasons for incomplete valuation or rejected input."""

    MISSING_PRICE = "missing_price"
    STALE_PRICE = "stale_price"
    PRICE_TYPE_REJECTED = "price_type_rejected"
    DATA_IDENTITY_MISSING = "data_identity_missing"


@dataclass(frozen=True, slots=True)
class ValuationConfig:
    """Immutable point-in-time valuation and sampling identity."""

    policy_version: str = "1.0.0"
    price_type_policy: ValuationPriceType = ValuationPriceType.RAW_MARKET
    staleness_policy: StalenessPolicy = StalenessPolicy.REJECT
    max_price_age: timedelta = timedelta(0)
    daily_sampling_policy: DailySamplingPolicy = DailySamplingPolicy.SESSION_CLOSE
    session_boundary_policy: SessionBoundaryPolicy = (
        SessionBoundaryPolicy.EXPLICIT_CALENDAR_SESSION
    )

    def __post_init__(self) -> None:
        """Validate every rule that can change a valuation result."""

        version = self.policy_version.strip()
        if not version:
            raise ValueError("policy_version must not be empty")
        if self.max_price_age < timedelta(0):
            raise ValueError("max_price_age must not be negative")
        price_type = ValuationPriceType(self.price_type_policy)
        if price_type is not ValuationPriceType.RAW_MARKET:
            raise ValueError("only raw market valuation is supported")
        object.__setattr__(self, "policy_version", version)
        object.__setattr__(self, "price_type_policy", price_type)
        object.__setattr__(self, "staleness_policy", StalenessPolicy(self.staleness_policy))
        object.__setattr__(
            self,
            "daily_sampling_policy",
            DailySamplingPolicy(self.daily_sampling_policy),
        )
        object.__setattr__(
            self,
            "session_boundary_policy",
            SessionBoundaryPolicy(self.session_boundary_policy),
        )

    @property
    def canonical_mapping(self) -> dict[str, str]:
        """Return stable identity fields for the backtest fingerprint."""

        return {
            "daily_sampling_policy": self.daily_sampling_policy.value,
            "max_price_age": _timedelta_text(self.max_price_age),
            "policy_version": self.policy_version,
            "price_type_policy": self.price_type_policy.value,
            "session_boundary_policy": self.session_boundary_policy.value,
            "staleness_policy": self.staleness_policy.value,
        }


@dataclass(frozen=True, slots=True)
class ValuationDiagnostic:
    """One auditable explanation for an incomplete valuation."""

    reason: ValuationDiagnosticReason
    instrument: Instrument | None
    message: str

    def __post_init__(self) -> None:
        """Normalize the stable diagnostic reason."""

        object.__setattr__(self, "reason", ValuationDiagnosticReason(self.reason))


@dataclass(frozen=True, slots=True)
class ValuationMark:
    """Price and market-value details for one ledger position."""

    position: Position
    price: Decimal | None
    price_time: datetime | None
    available_at: datetime | None
    data_identity: str | None
    market_value: Decimal | None
    unrealized_pnl: Decimal | None


@dataclass(frozen=True, slots=True)
class ValuationAudit:
    """Immutable valuation tied to one accepted ledger snapshot."""

    snapshot: PortfolioSnapshot
    snapshot_id: str
    valuation_timestamp: datetime
    cash: Decimal
    marks: tuple[ValuationMark, ...]
    market_value: Decimal | None
    partial_market_value: Decimal
    equity: Decimal | None
    partial_equity: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal | None
    total_pnl: Decimal | None
    status: ValuationCompleteness
    diagnostics: tuple[ValuationDiagnostic, ...]

    def __post_init__(self) -> None:
        """Validate the snapshot link and valuation timestamp."""

        _validate_utc(self.valuation_timestamp, "valuation_timestamp")
        if self.snapshot_id != self.snapshot.snapshot_id:
            raise ValueError("snapshot_id does not match snapshot content")
        object.__setattr__(self, "status", ValuationCompleteness(self.status))
        if self.status is ValuationCompleteness.COMPLETE:
            if self.equity is None or self.market_value is None:
                raise ValueError("complete valuation must contain equity and market value")
            if self.unrealized_pnl is None or self.total_pnl is None:
                raise ValueError("complete valuation must contain P&L values")
        elif self.equity is not None or self.market_value is not None:
            raise ValueError("incomplete valuation must not expose complete net value")

    @property
    def identity(self) -> tuple[datetime, str]:
        """Return the stable snapshot/time key used by curve recorders."""

        return self.valuation_timestamp, self.snapshot_id

    def canonical_mapping(self) -> dict[str, object]:
        """Return deterministic audit content for conflict detection."""

        return {
            "cash": format(self.cash, "f"),
            "diagnostics": tuple(
                {
                    "instrument": (
                        None
                        if item.instrument is None
                        else {
                            "exchange": item.instrument.exchange,
                            "symbol": item.instrument.symbol,
                        }
                    ),
                    "message": item.message,
                    "reason": item.reason.value,
                }
                for item in self.diagnostics
            ),
            "equity": None if self.equity is None else format(self.equity, "f"),
            "market_value": (
                None if self.market_value is None else format(self.market_value, "f")
            ),
            "marks": tuple(
                {
                    "available_at": (
                        None if item.available_at is None else item.available_at.isoformat()
                    ),
                    "data_identity": item.data_identity,
                    "instrument": {
                        "exchange": item.position.instrument.exchange,
                        "symbol": item.position.instrument.symbol,
                    },
                    "market_value": (
                        None
                        if item.market_value is None
                        else format(item.market_value, "f")
                    ),
                    "price": None if item.price is None else format(item.price, "f"),
                    "price_time": None if item.price_time is None else item.price_time.isoformat(),
                    "quantity": format(item.position.quantity, "f"),
                }
                for item in self.marks
            ),
            "partial_equity": format(self.partial_equity, "f"),
            "partial_market_value": format(self.partial_market_value, "f"),
            "realized_pnl": format(self.realized_pnl, "f"),
            "snapshot_id": self.snapshot_id,
            "status": self.status.value,
            "total_pnl": None if self.total_pnl is None else format(self.total_pnl, "f"),
            "unrealized_pnl": (
                None if self.unrealized_pnl is None else format(self.unrealized_pnl, "f")
            ),
            "valuation_timestamp": self.valuation_timestamp.isoformat(),
        }


class PointInTimeValuator:
    """Value accepted ledger snapshots without changing ledger history."""

    def __init__(self, config: ValuationConfig | None = None) -> None:
        """Create a pure valuation service with explicit freshness rules."""

        self._config = config or ValuationConfig()

    @property
    def config(self) -> ValuationConfig:
        """Return the immutable valuation configuration."""

        return self._config

    def valuate(
        self,
        snapshot: PortfolioSnapshot,
        prices: Mapping[Instrument, ValuationPrice],
        *,
        as_of: datetime,
    ) -> ValuationAudit:
        """Create one audit from a snapshot and only prices available at ``as_of``."""

        _validate_utc(as_of, "as_of")
        if snapshot.last_event_time is not None and snapshot.last_event_time > as_of:
            raise FutureValuationPriceError("snapshot event occurs after valuation timestamp")

        marks: list[ValuationMark] = []
        diagnostics: list[ValuationDiagnostic] = []
        partial_market_value = Decimal("0")
        complete_market_value = Decimal("0")
        complete_unrealized = Decimal("0")
        for position in snapshot.positions:
            price = prices.get(position.instrument)
            if price is None:
                marks.append(ValuationMark(position, None, None, None, None, None, None))
                diagnostics.append(
                    ValuationDiagnostic(
                        ValuationDiagnosticReason.MISSING_PRICE,
                        position.instrument,
                        "no valuation price was supplied for the held position",
                    )
                )
                continue
            if price.instrument != position.instrument:
                diagnostics.append(
                    ValuationDiagnostic(
                        ValuationDiagnosticReason.PRICE_TYPE_REJECTED,
                        position.instrument,
                        "valuation price instrument does not match the position",
                    )
                )
                marks.append(ValuationMark(position, None, None, None, None, None, None))
                continue
            if price.available_at > as_of or price.price_time > as_of:
                raise FutureValuationPriceError(
                    f"valuation price is not available at {as_of.isoformat()}"
                )
            if price.price_type is not self._config.price_type_policy:
                diagnostics.append(
                    ValuationDiagnostic(
                        ValuationDiagnosticReason.PRICE_TYPE_REJECTED,
                        position.instrument,
                        "valuation price type is outside the configured policy",
                    )
                )
                marks.append(ValuationMark(position, None, None, None, None, None, None))
                continue
            if not price.data_identity.strip():
                diagnostics.append(
                    ValuationDiagnostic(
                        ValuationDiagnosticReason.DATA_IDENTITY_MISSING,
                        position.instrument,
                        "valuation price lacks a data identity",
                    )
                )
                marks.append(ValuationMark(position, None, None, None, None, None, None))
                continue
            if (
                self._config.staleness_policy is StalenessPolicy.REJECT
                and as_of - price.price_time > self._config.max_price_age
            ):
                diagnostics.append(
                    ValuationDiagnostic(
                        ValuationDiagnosticReason.STALE_PRICE,
                        position.instrument,
                        "valuation price is older than the configured freshness window",
                    )
                )
                marks.append(
                    ValuationMark(
                        position,
                        None,
                        price.price_time,
                        price.available_at,
                        price.data_identity,
                        None,
                        None,
                    )
                )
                continue
            value = position.quantity * price.price
            pnl = value - position.cost_basis
            partial_market_value += value
            complete_market_value += value
            complete_unrealized += pnl
            marks.append(
                ValuationMark(
                    position,
                    price.price,
                    price.price_time,
                    price.available_at,
                    price.data_identity,
                    value,
                    pnl,
                )
            )

        status = (
            ValuationCompleteness.COMPLETE
            if not diagnostics
            else ValuationCompleteness.INCOMPLETE
        )
        partial_equity = snapshot.cash + partial_market_value
        if status is ValuationCompleteness.INCOMPLETE:
            market_value = None
            equity = None
            unrealized_pnl = None
            total_pnl = None
        else:
            market_value = complete_market_value
            equity = snapshot.cash + complete_market_value
            unrealized_pnl = complete_unrealized
            total_pnl = snapshot.realized_pnl + complete_unrealized
        return ValuationAudit(
            snapshot=snapshot,
            snapshot_id=snapshot.snapshot_id,
            valuation_timestamp=as_of,
            cash=snapshot.cash,
            marks=tuple(marks),
            market_value=market_value,
            partial_market_value=partial_market_value,
            equity=equity,
            partial_equity=partial_equity,
            realized_pnl=snapshot.realized_pnl,
            unrealized_pnl=unrealized_pnl,
            total_pnl=total_pnl,
            status=status,
            diagnostics=tuple(diagnostics),
        )


def _timedelta_text(value: timedelta) -> str:
    """Serialize a timedelta without relying on floating-point seconds."""

    total_microseconds = (
        value.days * 86_400_000_000 + value.seconds * 1_000_000 + value.microseconds
    )
    return str(total_microseconds)


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC timestamp."""

    if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
