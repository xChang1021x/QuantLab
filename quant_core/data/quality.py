"""Deterministic quality reporting for normalized market data."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from quant_core.data.contracts import MarketBar
from quant_core.data.providers import HistoricalDataRequest


class QualitySeverity(StrEnum):
    """Severity assigned to a data quality issue."""

    WARNING = "warning"
    ERROR = "error"


class QualityIssueCode(StrEnum):
    """Stable codes for machine-readable quality reporting."""

    EMPTY_DATA = "empty_data"
    DUPLICATE_TIMESTAMP = "duplicate_timestamp"
    OUT_OF_ORDER = "out_of_order"
    OUT_OF_RANGE = "out_of_range"
    INSTRUMENT_MISMATCH = "instrument_mismatch"
    TIMEFRAME_MISMATCH = "timeframe_mismatch"
    SOURCE_MISMATCH = "source_mismatch"
    DATA_VERSION_MISMATCH = "data_version_mismatch"
    PRICE_ADJUSTMENT_MISMATCH = "price_adjustment_mismatch"


@dataclass(frozen=True, slots=True)
class DataQualityIssue:
    """One deterministic issue found while inspecting market data."""

    code: QualityIssueCode
    severity: QualitySeverity
    message: str
    bar_index: int | None = None
    timestamp: datetime | None = None


@dataclass(frozen=True, slots=True)
class DataQualityReport:
    """Immutable quality result for a batch of normalized bars."""

    bars_checked: int
    issues: tuple[DataQualityIssue, ...]

    @property
    def errors(self) -> tuple[DataQualityIssue, ...]:
        """Return only blocking quality issues."""

        return tuple(issue for issue in self.issues if issue.severity is QualitySeverity.ERROR)

    @property
    def warnings(self) -> tuple[DataQualityIssue, ...]:
        """Return non-blocking quality issues."""

        return tuple(issue for issue in self.issues if issue.severity is QualitySeverity.WARNING)

    @property
    def is_valid(self) -> bool:
        """Return whether the batch has no blocking issues."""

        return not self.errors


def validate_market_bars(
    bars: Sequence[MarketBar],
    *,
    request: HistoricalDataRequest | None = None,
    expected_source: str | None = None,
    expected_data_version: str | None = None,
) -> DataQualityReport:
    """Inspect bars without sorting, deduplicating, or mutating them.

    The validator checks batch consistency and, when supplied, the request
    contract. Empty results are warnings because a valid market query may have
    no bars; callers can decide whether that is acceptable for their workflow.
    """

    issues: list[DataQualityIssue] = []
    if not bars:
        issues.append(
            DataQualityIssue(
                code=QualityIssueCode.EMPTY_DATA,
                severity=QualitySeverity.WARNING,
                message="market data batch is empty",
            )
        )
        return DataQualityReport(bars_checked=0, issues=tuple(issues))

    first_bar = bars[0]
    previous_timestamp: datetime | None = None
    for index, bar in enumerate(bars):
        if previous_timestamp is not None:
            if bar.timestamp == previous_timestamp:
                issues.append(
                    DataQualityIssue(
                        code=QualityIssueCode.DUPLICATE_TIMESTAMP,
                        severity=QualitySeverity.ERROR,
                        message="duplicate bar timestamp",
                        bar_index=index,
                        timestamp=bar.timestamp,
                    )
                )
            elif bar.timestamp < previous_timestamp:
                issues.append(
                    DataQualityIssue(
                        code=QualityIssueCode.OUT_OF_ORDER,
                        severity=QualitySeverity.ERROR,
                        message="bar timestamps are not strictly chronological",
                        bar_index=index,
                        timestamp=bar.timestamp,
                    )
                )

        if bar.instrument != first_bar.instrument:
            issues.append(
                DataQualityIssue(
                    code=QualityIssueCode.INSTRUMENT_MISMATCH,
                    severity=QualitySeverity.ERROR,
                    message="batch contains more than one instrument",
                    bar_index=index,
                    timestamp=bar.timestamp,
                )
            )
        if bar.timeframe is not first_bar.timeframe:
            issues.append(
                DataQualityIssue(
                    code=QualityIssueCode.TIMEFRAME_MISMATCH,
                    severity=QualitySeverity.ERROR,
                    message="batch contains more than one timeframe",
                    bar_index=index,
                    timestamp=bar.timestamp,
                )
            )
        if bar.metadata.source != first_bar.metadata.source:
            issues.append(
                DataQualityIssue(
                    code=QualityIssueCode.SOURCE_MISMATCH,
                    severity=QualitySeverity.ERROR,
                    message="batch contains more than one data source",
                    bar_index=index,
                    timestamp=bar.timestamp,
                )
            )
        if bar.metadata.data_version != first_bar.metadata.data_version:
            issues.append(
                DataQualityIssue(
                    code=QualityIssueCode.DATA_VERSION_MISMATCH,
                    severity=QualitySeverity.ERROR,
                    message="batch contains more than one data version",
                    bar_index=index,
                    timestamp=bar.timestamp,
                )
            )
        if bar.metadata.price_adjustment is not first_bar.metadata.price_adjustment:
            issues.append(
                DataQualityIssue(
                    code=QualityIssueCode.PRICE_ADJUSTMENT_MISMATCH,
                    severity=QualitySeverity.ERROR,
                    message="batch contains mixed price adjustment states",
                    bar_index=index,
                    timestamp=bar.timestamp,
                )
            )

        if request is not None:
            if bar.instrument != request.instrument:
                issues.append(
                    DataQualityIssue(
                        code=QualityIssueCode.INSTRUMENT_MISMATCH,
                        severity=QualitySeverity.ERROR,
                        message="bar instrument does not match request",
                        bar_index=index,
                        timestamp=bar.timestamp,
                    )
                )
            if bar.timeframe is not request.timeframe:
                issues.append(
                    DataQualityIssue(
                        code=QualityIssueCode.TIMEFRAME_MISMATCH,
                        severity=QualitySeverity.ERROR,
                        message="bar timeframe does not match request",
                        bar_index=index,
                        timestamp=bar.timestamp,
                    )
                )
            if not request.start <= bar.timestamp < request.end:
                issues.append(
                    DataQualityIssue(
                        code=QualityIssueCode.OUT_OF_RANGE,
                        severity=QualitySeverity.ERROR,
                        message="bar timestamp is outside the request interval",
                        bar_index=index,
                        timestamp=bar.timestamp,
                    )
                )
            if bar.metadata.price_adjustment is not request.price_adjustment:
                issues.append(
                    DataQualityIssue(
                        code=QualityIssueCode.PRICE_ADJUSTMENT_MISMATCH,
                        severity=QualitySeverity.ERROR,
                        message="bar price adjustment does not match request",
                        bar_index=index,
                        timestamp=bar.timestamp,
                    )
                )

        if expected_source is not None and bar.metadata.source != expected_source:
            issues.append(
                DataQualityIssue(
                    code=QualityIssueCode.SOURCE_MISMATCH,
                    severity=QualitySeverity.ERROR,
                    message="bar source does not match expected source",
                    bar_index=index,
                    timestamp=bar.timestamp,
                )
            )
        if expected_data_version is not None and bar.metadata.data_version != expected_data_version:
            issues.append(
                DataQualityIssue(
                    code=QualityIssueCode.DATA_VERSION_MISMATCH,
                    severity=QualitySeverity.ERROR,
                    message="bar data version does not match expected version",
                    bar_index=index,
                    timestamp=bar.timestamp,
                )
            )

        previous_timestamp = bar.timestamp

    return DataQualityReport(bars_checked=len(bars), issues=tuple(issues))
