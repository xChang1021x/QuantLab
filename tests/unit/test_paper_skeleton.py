"""Contract and dependency-boundary tests for the P5 engineering skeleton."""

from __future__ import annotations

import ast
import logging
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from quant_core.data.contracts import Instrument
from quant_core.paper import (
    AccountCommandResult,
    AccountCommandStatus,
    AccountWriter,
    AuditLogger,
    AuditLogRecord,
    ClockObservation,
    ConnectionState,
    ContractViolation,
    EventId,
    ExecutionDecision,
    ExecutionDecisionStatus,
    MarketDataProvider,
    MarketEvent,
    MarketEventType,
    PaperClock,
    PaperExecutionPolicy,
    PaperOrderIntent,
    PaperOrderSide,
    PaperQuote,
    RecoveryResult,
    RecoveryStatus,
    RiskCheck,
    RiskDecision,
    RiskDecisionStatus,
    RiskEvaluationContext,
    RuntimeCheckpoint,
    StateRecovery,
    build_audit_record,
    get_logger,
    log_audit_record,
    redact_fields,
)
from quant_core.paper.errors import (
    DuplicateIdentityError,
    IdentityConflictError,
    InvalidStateError,
    ReconciliationRequiredError,
    StaleDataError,
    ValidationError,
)
from quant_core.paper.types import AccountId, ClientOrderId, OrderId, QuoteId, StrategyRunId

NOW = datetime(2026, 1, 2, 15, 0, tzinfo=UTC)
INSTRUMENT = Instrument(symbol="AAPL", exchange="NASDAQ")


def _event() -> MarketEvent:
    return MarketEvent(
        event_id=EventId("event-1"),
        instrument=INSTRUMENT,
        event_type=MarketEventType.QUOTE,
        event_time=NOW,
        received_at=NOW + timedelta(milliseconds=10),
        available_at=NOW + timedelta(milliseconds=10),
        source="fake-provider",
        source_sequence=1,
        schema_version="1",
        payload_identity="payload-1",
    )


def _intent() -> PaperOrderIntent:
    return PaperOrderIntent(
        order_id=OrderId("order-1"),
        client_order_id=ClientOrderId("client-order-1"),
        command_id="command-1",
        account_id=AccountId("paper-usd"),
        strategy_run_id=StrategyRunId("strategy-run-1"),
        instrument=INSTRUMENT,
        side=PaperOrderSide.BUY,
        quantity=Decimal("1"),
        created_at=NOW,
    )


class FakeProvider:
    """Minimal structural implementation for the provider port."""

    connection_state = ConnectionState.CONNECTED

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    async def subscribe(self, instruments: Sequence[Instrument]) -> None:
        return None

    async def unsubscribe(self, instruments: Sequence[Instrument]) -> None:
        return None

    def event_stream(self) -> AsyncIterator[MarketEvent]:
        async def empty() -> AsyncIterator[MarketEvent]:
            if False:
                yield _event()

        return empty()


class FakeClock:
    def now(self) -> datetime:
        return NOW


class FakeWriter:
    async def submit_order(self, intent: PaperOrderIntent) -> AccountCommandResult:
        return AccountCommandResult(status=AccountCommandStatus.ACCEPTED, order_id=intent.order_id)

    async def cancel_order(
        self,
        account_id: AccountId,
        order_id: OrderId,
        client_order_id: ClientOrderId,
        requested_at: datetime,
    ) -> AccountCommandResult:
        return AccountCommandResult(status=AccountCommandStatus.ACCEPTED, order_id=order_id)


class FakeExecutionPolicy:
    def evaluate(
        self,
        intent: PaperOrderIntent,
        quote: PaperQuote,
        processing_time: datetime,
    ) -> ExecutionDecision:
        return ExecutionDecision(status=ExecutionDecisionStatus.ELIGIBLE, quote_id=quote.quote_id)


class FakeRiskCheck:
    def evaluate(
        self,
        intent: PaperOrderIntent,
        context: RiskEvaluationContext,
    ) -> RiskDecision:
        return RiskDecision(status=RiskDecisionStatus.APPROVED)


class FakeRecovery:
    async def recover(self, checkpoint: RuntimeCheckpoint) -> RecoveryResult:
        return RecoveryResult(status=RecoveryStatus.RESTORED)


class FakeAuditLogger:
    def __init__(self) -> None:
        self.records: list[AuditLogRecord] = []

    def record(self, record: AuditLogRecord) -> None:
        self.records.append(record)


def test_protocols_accept_structural_fake_implementations() -> None:
    assert isinstance(FakeProvider(), MarketDataProvider)
    assert isinstance(FakeClock(), PaperClock)
    assert isinstance(FakeWriter(), AccountWriter)
    assert isinstance(FakeExecutionPolicy(), PaperExecutionPolicy)
    assert isinstance(FakeRiskCheck(), RiskCheck)
    assert isinstance(FakeRecovery(), StateRecovery)
    assert isinstance(FakeAuditLogger(), AuditLogger)


def test_utc_and_decimal_boundaries_reject_unsafe_values() -> None:
    with pytest.raises(ValidationError, match="aware UTC"):
        ClockObservation(processing_time=datetime(2026, 1, 2), available_at=NOW)

    with pytest.raises(ValidationError, match="Decimal"):
        PaperOrderIntent(
            order_id=OrderId("order-1"),
            client_order_id=ClientOrderId("client-order-1"),
            command_id="command-1",
            account_id=AccountId("paper-usd"),
            strategy_run_id=StrategyRunId("strategy-run-1"),
            instrument=INSTRUMENT,
            side=PaperOrderSide.BUY,
            quantity=1.0,  # type: ignore[arg-type]
            created_at=NOW,
        )

    with pytest.raises(ValidationError, match="finite"):
        PaperOrderIntent(
            order_id=OrderId("order-1"),
            client_order_id=ClientOrderId("client-order-1"),
            command_id="command-1",
            account_id=AccountId("paper-usd"),
            strategy_run_id=StrategyRunId("strategy-run-1"),
            instrument=INSTRUMENT,
            side=PaperOrderSide.BUY,
            quantity=Decimal("NaN"),
            created_at=NOW,
        )


def test_order_identity_fields_are_normalized_and_stable() -> None:
    normalized = replace(
        _intent(),
        order_id=OrderId(" order-1 "),
        client_order_id=ClientOrderId(" client-order-1 "),
        command_id=" command-1 ",
        account_id=AccountId(" paper-usd "),
        strategy_run_id=StrategyRunId(" strategy-run-1 "),
    )
    assert normalized == _intent()
    assert normalized.order_id == "order-1"
    assert normalized.client_order_id == "client-order-1"
    assert normalized.command_id == "command-1"
    assert normalized.account_id == "paper-usd"
    assert normalized.strategy_run_id == "strategy-run-1"


@pytest.mark.parametrize(
    "field_name",
    ("order_id", "client_order_id", "command_id", "account_id", "strategy_run_id"),
)
@pytest.mark.parametrize("invalid_value", ("", "   ", 123))
def test_order_identity_fields_reject_empty_or_non_string_values(
    field_name: str,
    invalid_value: object,
) -> None:
    with pytest.raises(ValidationError, match=field_name):
        replace(_intent(), **{field_name: invalid_value})


def test_event_and_checkpoint_keep_causal_utc_boundaries() -> None:
    event = _event()
    quote = PaperQuote(
        quote_id=QuoteId("quote-1"),
        event=event,
        bid_price=Decimal("100"),
        ask_price=Decimal("100.10"),
        bid_size=Decimal("1"),
        ask_size=Decimal("1"),
    )
    assert quote.event.event_id == EventId("event-1")

    with pytest.raises(ContractViolation, match="available_at"):
        ClockObservation(processing_time=NOW, available_at=NOW + timedelta(seconds=1))

    checkpoint = RuntimeCheckpoint(
        account_id=AccountId("paper-usd"),
        account_version=1,
        strategy_run_id=StrategyRunId("strategy-run-1"),
        strategy_version="1.0.0",
        last_event_id=EventId("event-1"),
        source_sequence=1,
        available_watermark=NOW,
        processing_watermark=NOW + timedelta(milliseconds=10),
        session_id="session-1",
        context_hash="hash-1",
        checkpoint_version="1",
    )
    assert checkpoint.account_version == 1


def test_market_event_available_at_must_not_precede_received_at() -> None:
    event = _event()
    assert replace(event, available_at=event.received_at) == event
    assert (
        replace(event, available_at=event.received_at + timedelta(seconds=1)).available_at
        > event.received_at
    )

    with pytest.raises(ContractViolation, match="received_at"):
        replace(event, available_at=NOW + timedelta(milliseconds=5))

    with pytest.raises(ContractViolation, match="event_time"):
        replace(
            event,
            event_time=NOW + timedelta(milliseconds=20),
            available_at=NOW + timedelta(milliseconds=15),
        )


@pytest.mark.parametrize("field_name", ("event_time", "received_at", "available_at"))
def test_market_event_timestamps_must_be_utc_aware(field_name: str) -> None:
    with pytest.raises(ValidationError, match="aware UTC"):
        replace(_event(), **{field_name: datetime(2026, 1, 2, 15, 0)})


def test_error_taxonomy_is_explicit() -> None:
    errors = (
        DuplicateIdentityError,
        IdentityConflictError,
        StaleDataError,
        InvalidStateError,
        ReconciliationRequiredError,
    )
    assert all(issubclass(error, Exception) for error in errors)
    assert ValidationError is not ContractViolation


def test_logging_redacts_sensitive_fields_and_adds_no_handler(
    caplog: pytest.LogCaptureFixture,
) -> None:
    safe = redact_fields(
        {
            "api_key": "secret-api-key",
            "nested": {"password": "secret-password"},
            "cash_balance": "not-a-secret",
        }
    )
    assert safe["api_key"] == "[REDACTED]"
    assert safe["nested"] == {"password": "[REDACTED]"}
    assert safe["cash_balance"] == "not-a-secret"

    logger = get_logger("quantlab.paper.test.logging")
    assert logger.handlers == []
    record = AuditLogRecord(
        event_name="direct_record",
        occurred_at=NOW,
        fields=(
            ("password", "direct-password"),
            ("nested", {"authorization": "direct-authorization"}),
            ("items", [{"DATABASE_URL": "postgresql://user:secret@host/db"}]),
            ("api_key", "direct-api-key"),
        ),
    )
    record_fields = dict(record.fields)
    assert record_fields["password"] == "[REDACTED]"
    assert record_fields["nested"] == {"authorization": "[REDACTED]"}
    assert record_fields["items"] == [{"DATABASE_URL": "[REDACTED]"}]
    assert record_fields["api_key"] == "[REDACTED]"

    built_record = build_audit_record("test_event", NOW, safe)
    with caplog.at_level(logging.INFO, logger=logger.name):
        log_audit_record(logger, record)
        log_audit_record(logger, built_record)
    assert "direct-password" not in caplog.text
    assert "direct-authorization" not in caplog.text
    assert "postgresql://user:secret@host/db" not in caplog.text
    assert "direct-api-key" not in caplog.text
    assert "secret-api-key" not in caplog.text
    assert "secret-password" not in caplog.text
    assert "[REDACTED]" in caplog.text


def test_paper_import_has_no_web_database_or_network_dependency() -> None:
    project_root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(project_root)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import quant_core.paper; "
                "blocked = {'fastapi', 'sqlalchemy', 'pydantic'} & set(sys.modules); "
                "assert not blocked, blocked"
            ),
        ],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_paper_source_imports_respect_dependency_boundary() -> None:
    package_root = Path(__file__).resolve().parents[2] / "quant_core" / "paper"
    forbidden = {"backend", "fastapi", "pydantic", "sqlalchemy", "alpaca", "ib_insync"}

    for path in package_root.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                imported = {node.module.split(".")[0]}
            else:
                continue
            assert not imported & forbidden, f"forbidden import in {path}: {imported & forbidden}"
