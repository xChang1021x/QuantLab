"""Tests for deterministic market data quality reports."""

from datetime import timedelta

from quant_core.data import (
    DataQualityReport,
    QualityIssueCode,
    validate_market_bars,
)
from tests.unit.test_data_providers import make_bar, make_request


def test_valid_batch_is_valid() -> None:
    """A consistent chronological batch has no quality issues."""

    report = validate_market_bars(
        (
            make_bar(make_request().start),
            make_bar(make_request().start + timedelta(minutes=5)),
        ),
        request=make_request(),
        expected_source="test-provider",
        expected_data_version="test-v1",
    )

    assert isinstance(report, DataQualityReport)
    assert report.bars_checked == 2
    assert report.is_valid
    assert report.errors == ()
    assert report.warnings == ()


def test_empty_batch_is_a_warning_not_an_error() -> None:
    """Empty provider results are visible without being falsely rejected."""

    report = validate_market_bars(())

    assert report.is_valid
    assert len(report.warnings) == 1
    assert report.warnings[0].code is QualityIssueCode.EMPTY_DATA


def test_quality_report_detects_order_and_duplicate_issues() -> None:
    """The report identifies both duplicate and out-of-order timestamps."""

    request = make_request()
    report = validate_market_bars(
        (
            make_bar(request.start + timedelta(minutes=5)),
            make_bar(request.start + timedelta(minutes=5)),
            make_bar(request.start),
        )
    )

    codes = {issue.code for issue in report.errors}
    assert QualityIssueCode.DUPLICATE_TIMESTAMP in codes
    assert QualityIssueCode.OUT_OF_ORDER in codes


def test_quality_report_detects_request_and_provenance_mismatches() -> None:
    """Request identity, source, and version expectations are enforced."""

    request = make_request()
    report = validate_market_bars(
        (make_bar(request.start, source="other-provider", data_version="other-v2"),),
        request=request,
        expected_source="test-provider",
        expected_data_version="test-v1",
    )

    codes = {issue.code for issue in report.errors}
    assert QualityIssueCode.SOURCE_MISMATCH in codes
    assert QualityIssueCode.DATA_VERSION_MISMATCH in codes


def test_quality_report_detects_out_of_range_bar() -> None:
    """A bar outside the half-open request interval is an error."""

    request = make_request()
    report = validate_market_bars(
        (make_bar(request.end),),
        request=request,
    )

    assert any(issue.code is QualityIssueCode.OUT_OF_RANGE for issue in report.errors)
