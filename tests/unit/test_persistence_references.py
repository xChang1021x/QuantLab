from dataclasses import replace
from datetime import UTC, timedelta, timezone
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.orm import Session

from backend.app.db.models.reference import Instrument, Strategy, TradingSession
from backend.app.persistence.contracts.dtos import RepositoryOperationStatus as S
from backend.app.persistence.errors import (
    CommitUnknownError,
    ConcurrencyConflictError,
    InvalidLifecycleError,
    PersistenceIntegrityError,
    PersistenceValidationError,
)
from backend.app.persistence.factory import SQLAlchemyUnitOfWorkFactory
from backend.app.persistence.mappers.reference import (
    InstrumentMapper,
    StrategyMapper,
    TradingSessionMapper,
)
from backend.app.persistence.unit_of_work import TransactionOutcome
from tests.reference_examples import IDS, NOW, natural, ports, put, records
from tests.unit.test_persistence_sqlalchemy_adapter import SpySession

MAPPERS = (InstrumentMapper, StrategyMapper, TradingSessionMapper)


@pytest.mark.parametrize("kind", ["routing", "listener", "engine_listener", "standard"])
def test_reference_factory_contract(kind):
    engine = create_engine("sqlite://")

    class Routed(Session):
        def get_bind(self, *args, **kwargs):
            return engine

    with (Routed if kind == "routing" else Session)(engine) as session:
        if kind == "listener":
            event.listen(session, "before_commit", lambda s: None)
        if kind == "engine_listener":
            event.listen(engine, "commit", lambda c: None)
        uow = SQLAlchemyUnitOfWorkFactory(session_factory=lambda: session).create()
        backend = uow.backend
        backend._require_active = Mock()
        with engine.connect() as conn:
            backend._connection = conn
            if kind == "standard":
                backend._check_reference_session()
            else:
                with pytest.raises(ConcurrencyConflictError):
                    backend._check_reference_session()
        uow.close()


def test_mixed_ownership_rejected(fake):
    from backend.app.persistence.repositories.reference import ReferenceRepositories

    uow, _, _ = fake
    other = SQLAlchemyUnitOfWorkFactory(session_factory=SpySession).create()
    with pytest.raises(InvalidLifecycleError):
        ReferenceRepositories.bind(uow, other.backend)
    other.close()


@pytest.mark.parametrize("index", range(3))
def test_exact_reference_mapping(index):
    r = records()[index]
    mapper = MAPPERS[index]
    model = (Instrument, Strategy, TradingSession)[index]
    values = mapper.bind(r)
    assert set(values) == set(model.__table__.c.keys())
    assert all(getattr(r, k) == v for k, v in values.items())
    with pytest.raises(AttributeError):
        r.created_at = NOW
    for invalid in ("", " ", " x", 1, "x\0", "\ud800"):
        with pytest.raises(PersistenceValidationError):
            replace(r, **{IDS[index]: invalid})
    for invalid_time in (
        None,
        NOW.replace(tzinfo=None),
        NOW.astimezone(timezone(timedelta(hours=3))),
    ):
        with pytest.raises(PersistenceValidationError):
            replace(r, created_at=invalid_time)
    values["created_at"] = NOW.astimezone(timezone(timedelta(hours=-4)))
    actual = mapper.read(values)
    assert type(actual) is type(r) and actual == r and actual.created_at.tzinfo is UTC
    for bad in (dict(values, created_at=None), dict(values, extra="bad"), {}):
        with pytest.raises(PersistenceIntegrityError):
            mapper.read(bad)


@pytest.mark.parametrize(
    ("index", "change"),
    [
        (0, dict(symbol="abc")),
        (0, dict(currency="US")),
        (0, dict(asset_class="")),
        (1, dict(parameter_fingerprint=" ")),
        (1, dict(data_version=None)),
        (2, dict(trading_day=NOW)),
        (2, dict(session_state="live")),
        (2, dict(timezone="UTC")),
        (2, dict(closed_at=NOW)),
        (2, dict(opened_at=NOW.replace(tzinfo=None))),
        (2, dict(opened_at=NOW.replace(hour=1))),
    ],
)
def test_bad_evidence(index, change):
    with pytest.raises(PersistenceValidationError):
        replace(records()[index], **change)


@pytest.fixture
def fake():
    session = SpySession()
    uow = SQLAlchemyUnitOfWorkFactory(session_factory=lambda: session).create()
    uow.backend._check_reference_session = Mock()
    replies = []

    def execute(stmt):
        sql = str(stmt.compile(dialect=dialect()))
        if sql.startswith("INSERT"):
            assert "ON CONFLICT DO NOTHING RETURNING" in sql
        else:
            assert sql.startswith("SELECT") and " LIMIT " not in sql
        result = Mock()
        result.mappings.return_value = replies.pop(0)
        return result

    uow.backend._execute = Mock(side_effect=execute)
    yield uow, replies, session
    uow.close()


@pytest.mark.parametrize("index", range(3))
def test_stage_replay_read_and_lifetime(index, fake):
    uow, replies, session = fake
    repo = ports(uow)[index]
    r = records()[index]
    key = getattr(r, IDS[index])
    row = MAPPERS[index].bind(r)
    before = [[]] if index else []
    with pytest.raises(InvalidLifecycleError):
        repo.get_by_id(key)
    with uow:
        replies.extend(before + [[row], [row], [row], [], []])
        staged = put(repo, r)
        assert staged.status == S.STAGED and staged.value == r
        assert repo.get_by_id(key) == natural(repo, r) == r
        assert repo.get_by_id("missing") is None and natural(repo, records()[index]) is None
        replies.extend(before + [[], [row]])
        duplicate = put(repo, r)
        assert duplicate.status == S.DUPLICATE_SAME_CONTENT
        assert duplicate.value == r and duplicate.value is not r
        replies.extend(before + [[], [row]])
        with pytest.raises(PersistenceValidationError):
            put(repo, replace(r, created_at=NOW + timedelta(seconds=1)))
        assert not replies and "commit" not in session.events
    with pytest.raises(InvalidLifecycleError):
        put(repo, r)


@pytest.mark.parametrize(
    ("index", "change"),
    [
        (0, dict(symbol="NEW")),
        (0, dict(exchange="XNYS")),
        (0, dict(instrument_id="other")),
        (1, dict(parameter_fingerprint="NEW")),
        (1, dict(data_version="2")),
        (1, dict(strategy_version="3")),
        (1, dict(strategy_id="other")),
        (2, dict(session_state="closed")),
        (2, dict(policy_version="new")),
        (2, dict(opened_at=NOW + timedelta(minutes=1))),
        (2, dict(closed_at=NOW + timedelta(hours=2))),
    ],
)
def test_collision(index, change, fake):
    uow, replies, _ = fake
    r = records()[index]
    row = MAPPERS[index].bind(r)
    replies.extend(([[]] if index else []) + [[], [row]])
    with uow:
        assert put(ports(uow)[index], replace(r, **change)).status == S.IDENTITY_CONFLICT
        assert not replies


def test_split_keys_invisible_conflict_and_ambiguous_session(fake):
    uow, replies, _ = fake
    a, _, day = records()
    b = records()[0]
    replies.extend(
        [[], list(map(InstrumentMapper.bind, [a, b])), [], [], [TradingSessionMapper.bind(day)] * 2]
    )
    with uow:
        instruments, _, sessions = ports(uow)
        assert put(instruments, replace(a, symbol=b.symbol)).status == S.IDENTITY_CONFLICT
        with pytest.raises(PersistenceIntegrityError):
            put(instruments, a)
        with pytest.raises(PersistenceIntegrityError):
            natural(sessions, day)


@pytest.mark.parametrize("model", [Instrument, Strategy, TradingSession])
def test_actual_mapper_binds_refused_before_checkout(model):
    first = create_engine("sqlite://")
    second = create_engine("sqlite://")
    with Session(first, binds={model: second}) as session:
        with pytest.raises(ConcurrencyConflictError):
            SQLAlchemyUnitOfWorkFactory(session_factory=lambda: session).create()


def test_failed_then_external_end_cannot_prove_rollback(fake):
    uow, _, session = fake
    uow.begin()
    session.errors["flush"] = ValueError()
    from backend.app.persistence.errors import PersistenceError

    with pytest.raises(PersistenceError):
        uow.flush()
    session.rollback()
    with pytest.raises(CommitUnknownError):
        uow.rollback()
    assert uow.transaction_outcome == TransactionOutcome.UNKNOWN


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
def test_result_cleanup_preserves_primary(fake, error):
    uow, _, _ = fake
    result = Mock()
    result.mappings.side_effect = error()
    result.close.side_effect = RuntimeError()
    uow.backend._execute = Mock(return_value=result)
    with uow:
        with pytest.raises(error):
            ports(uow)[0].get_by_id("id")
        result.close.assert_called_once()
        assert uow.transaction_outcome == TransactionOutcome.FAILED
