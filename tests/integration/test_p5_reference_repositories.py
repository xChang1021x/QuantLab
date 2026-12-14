from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC
from queue import Queue
from time import monotonic, sleep
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.models.reference import Instrument, Strategy, TradingSession
from backend.app.persistence.contracts.dtos import PersistenceIdentity
from backend.app.persistence.contracts.dtos import RepositoryOperationStatus as S
from backend.app.persistence.errors import (
    ConcurrencyConflictError,
    InvalidLifecycleError,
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

pytestmark = [pytest.mark.integration, pytest.mark.p5_repository_runtime]
TABLES = (Instrument.__table__, Strategy.__table__, TradingSession.__table__)
MAPPERS = (InstrumentMapper, StrategyMapper, TradingSessionMapper)


@pytest.fixture
def factory(repository_runtime_engine):
    return SQLAlchemyUnitOfWorkFactory(
        session_factory=sessionmaker(
            bind=repository_runtime_engine, autoflush=False, expire_on_commit=False
        )
    )


def observe(conn, index, r, expected):
    table = TABLES[index]
    c = table.c
    key = c[IDS[index]] == getattr(r, IDS[index])
    if index == 0:
        key |= (c.exchange == r.exchange) & (c.symbol == r.symbol)
    elif index == 1:
        key |= (
            (c.strategy_name == r.strategy_name)
            & (c.strategy_version == r.strategy_version)
            & (c.parameter_fingerprint == r.parameter_fingerprint)
        )
    else:
        key |= (c.exchange == r.exchange) & (c.trading_day == r.trading_day)
    rows = conn.execute(select(table).where(key)).mappings().all()
    assert [dict(row) for row in rows] == (
        [] if expected is None else [MAPPERS[index].bind(expected)]
    )


def changed(index, r):
    return replace(
        r,
        **({"identity_version": "other"}, {"data_version": "other"}, {"policy_version": "other"})[
            index
        ],
    )


def test_reference_visibility_and_replays(factory, repository_runtime_connection):
    for outcome in ("commit", "rollback", "exit"):
        examples = records(summer=outcome == "commit")
        with factory.create() as u:
            bound = ports(u)
            for index, (repo, r) in enumerate(zip(bound, examples, strict=True)):
                assert repo.get_by_id(getattr(r, IDS[index])) is None
                assert natural(repo, r) is None
                result = put(repo, r)
                assert result.status == S.STAGED and result.value == r
                actual = repo.get_by_id(getattr(r, IDS[index]))
                assert type(actual) is type(r) and actual == natural(repo, r) == r
                assert actual.created_at.tzinfo is UTC
                if index == 2:
                    assert actual.opened_at.tzinfo is actual.closed_at.tzinfo is UTC
                observe(repository_runtime_connection, index, r, None)
            if outcome == "commit":
                u.commit()
            elif outcome == "rollback":
                u.rollback()
        for index, r in enumerate(examples):
            with pytest.raises(InvalidLifecycleError):
                put(bound[index], r)
            observe(repository_runtime_connection, index, r, r if outcome == "commit" else None)
        if outcome == "commit":
            with factory.create() as other:
                for index, (repo, r) in enumerate(zip(ports(other), examples, strict=True)):
                    result = put(repo, r)
                    assert result.status == S.DUPLICATE_SAME_CONTENT and result.value == r
                    assert put(repo, changed(index, r)).status == S.IDENTITY_CONFLICT
                    assert (
                        put(repo, replace(r, **{IDS[index]: uuid4().hex})).status
                        == S.IDENTITY_CONFLICT
                    )
                    if index == 1:
                        assert (
                            put(repo, replace(r, parameter_fingerprint="other")).status
                            == S.IDENTITY_CONFLICT
                        )
                        with pytest.raises(PersistenceValidationError):
                            put(
                                repo,
                                replace(r, strategy_id=uuid4().hex, parameter_fingerprint="other"),
                            )
                    assert natural(repo, r) == r
                other.rollback()
            for index, r in enumerate(examples):
                observe(repository_runtime_connection, index, r, r)


def test_reference_conflict_abandons_batch(factory, repository_runtime_connection):
    i, s, day = records()
    with factory.create() as u:
        assert put(ports(u)[1], s).status == S.STAGED
        u.commit()
    with factory.create() as u:
        a, b, c = ports(u)
        assert put(a, i).status == put(c, day).status == S.STAGED
        assert put(b, changed(1, s)).status == S.IDENTITY_CONFLICT
        u.rollback()
    for index, r in enumerate((i, s, day)):
        observe(repository_runtime_connection, index, r, s if index == 1 else None)


def test_reference_schema_only_calendar_probes(repository_runtime_connection):
    conn = repository_runtime_connection
    day = records()[2]
    table = TradingSession.__table__
    values = TradingSessionMapper.bind(day)
    for field, value, constraint in [
        ("closed_at", NOW, "ck_trading_sessions_close_after_open"),
        ("session_state", "bad", "ck_trading_sessions_state"),
    ]:
        with pytest.raises(IntegrityError) as failure:
            conn.execute(table.insert().values({**values, field: value}))
        assert failure.value.orig.sqlstate == "23514"
        assert failure.value.orig.diag.constraint_name == constraint
        conn.rollback()
    conn.execute(table.insert(), [values, dict(values, session_id=uuid4().hex)])
    assert len(conn.execute(select(table).where(table.c.exchange == day.exchange)).all()) == 2
    conn.rollback()


def test_reference_unknown_blocks_followup(
    repository_runtime_engine, repository_runtime_connection
):
    class LostReply(Session):
        def commit(self):
            super().commit()
            raise KeyboardInterrupt()

    r = records()[0]
    identity = PersistenceIdentity.from_pairs(instrument_id=r.instrument_id)
    factory = SQLAlchemyUnitOfWorkFactory(
        session_factory=lambda: LostReply(repository_runtime_engine)
    )
    with factory.create(correlation_identity=identity) as u:
        repo = ports(u)[0]
        assert put(repo, r).status == S.STAGED
        with pytest.raises(KeyboardInterrupt):
            u.commit()
        assert u.commit_receipt.correlation_identity == identity
        with pytest.raises(InvalidLifecycleError):
            put(repo, r)
        with pytest.raises(InvalidLifecycleError):
            natural(repo, r)
    assert u.transaction_outcome == TransactionOutcome.UNKNOWN
    observe(repository_runtime_connection, 0, r, r)


def race(factory, conn, index, mode):
    r = records()[index]
    contender = r
    if mode == "natural":
        contender = replace(r, **{IDS[index]: uuid4().hex})
    elif mode == "different":
        contender = changed(index, r)
    ready = Queue()

    def compete():
        with factory.create() as second:
            ready.put(second.backend._connection.scalar(text("SELECT pg_backend_pid()")))
            try:
                result = put(ports(second)[index], contender)
            except ConcurrencyConflictError as exc:
                assert mode == "timeout" and exc.diagnostic.sqlstate == "55P03"
                assert second.transaction_outcome == TransactionOutcome.FAILED
                with pytest.raises(InvalidLifecycleError):
                    second.commit()
                return None
            if result.status == S.STAGED:
                second.commit()
            return result.status

    with ThreadPoolExecutor(max_workers=1) as pool, factory.create() as first:
        assert put(ports(first)[index], r).status == S.STAGED
        pid = first.backend._connection.scalar(text("SELECT pg_backend_pid()"))
        job = pool.submit(compete)
        other = ready.get(timeout=15)
        assert other != pid
        deadline = monotonic() + 1.8
        while pid not in conn.scalar(text("SELECT pg_blocking_pids(:pid)"), {"pid": other}):
            assert monotonic() < deadline
            sleep(0.01)
        if mode == "timeout":
            assert job.result(timeout=8) is None
        if mode == "rollback":
            first.rollback()
        else:
            first.commit()
        expected = {"same": S.DUPLICATE_SAME_CONTENT, "rollback": S.STAGED, "timeout": None}
        assert job.result(timeout=8) == expected.get(mode, S.IDENTITY_CONFLICT)
    observe(conn, index, r, r)
    observe(conn, index, contender, r)


def test_reference_instrument_concurrency(factory, repository_runtime_connection):
    for mode in ("same", "different", "natural", "rollback", "timeout"):
        race(factory, repository_runtime_connection, 0, mode)


def test_reference_strategy_concurrency(factory, repository_runtime_connection):
    for mode in ("same", "different", "natural", "rollback", "timeout"):
        race(factory, repository_runtime_connection, 1, mode)


def test_reference_session_concurrency(factory, repository_runtime_connection):
    for mode in ("same", "different", "rollback", "timeout"):
        race(factory, repository_runtime_connection, 2, mode)
