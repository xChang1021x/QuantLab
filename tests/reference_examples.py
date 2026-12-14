from datetime import UTC, datetime, timedelta
from uuid import uuid4

from backend.app.persistence.contracts.reference import (
    InstrumentRecord,
    StrategyRecord,
    TradingSessionRecord,
)
from backend.app.persistence.repositories.reference import ReferenceRepositories

NOW = datetime(2026, 1, 5, 14, 30, 0, 123456, tzinfo=UTC)


def records(summer=False):
    key = uuid4().hex
    start = NOW.replace(month=7, day=6, hour=13) if summer else NOW
    return (
        InstrumentRecord("i" + key, "XNAS", "A" + key.upper(), "stock", "EUR", "v1", NOW),
        StrategyRecord("s" + key, "Alpha" + key, "v2", "Fp-" + key, "data-1", NOW),
        TradingSessionRecord(
            "t" + key,
            "X" + key.upper(),
            start.date(),
            "America/New_York",
            start,
            start + timedelta(hours=6, minutes=30),
            "scheduled",
            "policy-1",
            NOW,
        ),
    )


def ports(uow):
    repos = ReferenceRepositories.bind(uow, uow.backend)
    return repos.instruments, repos.strategies, repos.trading_sessions


def put(repo, record):
    if isinstance(record, StrategyRecord):
        return repo.insert_version(record)
    return repo.insert_if_absent(record)


def natural(repo, r):
    if isinstance(r, StrategyRecord):
        return repo.get_by_version(r.strategy_name, r.strategy_version, r.parameter_fingerprint)
    if isinstance(r, InstrumentRecord):
        return repo.get_by_exchange_symbol(r.exchange, r.symbol)
    return repo.get_for_exchange_day(r.exchange, r.trading_day)


IDS = ("instrument_id", "strategy_id", "session_id")
