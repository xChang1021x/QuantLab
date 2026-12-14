"""UoW-scoped PostgreSQL global references. No public arbitrary SQL API."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import cast

from sqlalchemy import Table, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.sql import ColumnElement, Executable

from backend.app.db.models.reference import Instrument, Strategy, TradingSession
from backend.app.persistence.adapters.sqlalchemy_transaction import SQLAlchemyTransactionBackend
from backend.app.persistence.contracts.dtos import PersistenceOperationResult
from backend.app.persistence.contracts.dtos import RepositoryOperationStatus as Status
from backend.app.persistence.contracts.reference import (
    InstrumentRecord,
    InstrumentRepository,
    StrategyRecord,
    StrategyRepository,
    TradingSessionRecord,
    TradingSessionRepository,
    check_day,
    check_market,
    check_text,
)
from backend.app.persistence.errors import (
    InvalidLifecycleError,
    PersistenceIntegrityError,
    PersistenceValidationError,
)
from backend.app.persistence.errors.postgresql import adapt_postgresql_error
from backend.app.persistence.mappers.reference import (
    InstrumentMapper,
    StrategyMapper,
    TradingSessionMapper,
)
from backend.app.persistence.unit_of_work import UnitOfWork


class _Scope:
    def __init__(self, uow: UnitOfWork, backend: SQLAlchemyTransactionBackend):
        if uow.backend is not backend:
            raise InvalidLifecycleError("foreign transaction backend")
        self.uow = uow
        self.backend = backend

    def guard(self) -> None:
        self.uow.assert_backend_owned(self.backend)
        try:
            self.backend._check_reference_session()
        except BaseException as exc:
            self.uow.record_operation_failure(exc)
            raise

    def rows[T](
        self, statement: Executable, read: Callable[[Mapping[str, object]], T]
    ) -> tuple[T, ...]:
        self.guard()
        try:
            result = self.backend._execute(statement)
            try:
                values = tuple(read(dict(row)) for row in result.mappings())
            except BaseException as primary:
                try:
                    result.close()
                except BaseException as cleanup:
                    primary.add_note(f"result cleanup failed: {type(cleanup).__name__}")
                raise
            result.close()
            return values
        except Exception as exc:
            error = adapt_postgresql_error(exc, phase="REFERENCE")
            self.uow.record_operation_failure(error)
            if error is exc:
                raise
            raise error from None
        except BaseException as exc:
            self.uow.record_operation_failure(exc)
            raise

    def one[T](
        self, table: Table, where: ColumnElement[bool], read: Callable[[Mapping[str, object]], T]
    ) -> T | None:
        values = self.rows(select(table).where(where), read)
        if len(values) > 1:
            raise PersistenceIntegrityError("ambiguous reference identity")
        return values[0] if values else None

    def stage[T: (InstrumentRecord, StrategyRecord, TradingSessionRecord)](
        self,
        table: Table,
        values: dict[str, object],
        read: Callable[[Mapping[str, object]], T],
        record: T,
        collision: ColumnElement[bool],
    ) -> PersistenceOperationResult[T]:
        statement = insert(table).values(values).on_conflict_do_nothing().returning(*table.c)
        inserted = self.rows(statement, read)
        if inserted:
            if inserted != (record,):
                error = PersistenceIntegrityError("unexpected reference RETURNING evidence")
                self.uow.record_operation_failure(error)
                raise error
            return PersistenceOperationResult(Status.STAGED, inserted[0])
        # New READ COMMITTED statement sees the winning transaction. Match both keys.
        originals = self.rows(select(table).where(collision), read)
        if not originals:
            raise PersistenceIntegrityError("no visible conflicting reference")
        if originals == (record,):
            return PersistenceOperationResult(Status.DUPLICATE_SAME_CONTENT, originals[0])
        if (
            len(originals) == 1
            and replace(record, created_at=originals[0].created_at) == originals[0]
        ):
            raise PersistenceValidationError("created_at-only difference requires approval")
        return PersistenceOperationResult(Status.IDENTITY_CONFLICT)


class _InstrumentRepository:
    _table = cast(Table, Instrument.__table__)

    def __init__(self, scope: _Scope) -> None:
        self._scope = scope

    def get_by_id(self, instrument_id: str) -> InstrumentRecord | None:
        """Read by exact global ID."""
        self._scope.guard()
        return self._scope.one(
            self._table,
            self._table.c.instrument_id == check_text(instrument_id),
            InstrumentMapper.read,
        )

    def get_by_exchange_symbol(self, exchange: str, symbol: str) -> InstrumentRecord | None:
        """Reject ambiguous evidence, never choose the first row."""
        self._scope.guard()
        check_market(exchange, symbol)
        c = self._table.c
        return self._scope.one(
            self._table,
            (c.exchange == check_text(exchange)) & (c.symbol == check_text(symbol)),
            InstrumentMapper.read,
        )

    def insert_if_absent(
        self, instrument: InstrumentRecord
    ) -> PersistenceOperationResult[InstrumentRecord]:
        """Stage one immutable fact without committing."""
        self._scope.guard()
        values = InstrumentMapper.bind(instrument)
        c = self._table.c
        pk = c.instrument_id == instrument.instrument_id
        natural = (c.exchange == instrument.exchange) & (c.symbol == instrument.symbol)

        return self._scope.stage(
            self._table, values, InstrumentMapper.read, instrument, pk | natural
        )


class _StrategyRepository:
    _table = cast(Table, Strategy.__table__)

    def __init__(self, scope: _Scope) -> None:
        self._scope = scope

    def get_by_id(self, strategy_id: str) -> StrategyRecord | None:
        """Read by exact global ID."""
        self._scope.guard()
        return self._scope.one(
            self._table, self._table.c.strategy_id == check_text(strategy_id), StrategyMapper.read
        )

    def get_by_version(self, name: str, version: str, fingerprint: str) -> StrategyRecord | None:
        """Reject ambiguous evidence, never choose the first row."""
        self._scope.guard()

        c = self._table.c
        return self._scope.one(
            self._table,
            (c.strategy_name == check_text(name))
            & (c.strategy_version == check_text(version))
            & (c.parameter_fingerprint == check_text(fingerprint)),
            StrategyMapper.read,
        )

    def insert_version(
        self, strategy: StrategyRecord
    ) -> PersistenceOperationResult[StrategyRecord]:
        """Stage one immutable fact without committing."""
        self._scope.guard()
        values = StrategyMapper.bind(strategy)
        c = self._table.c
        pk = c.strategy_id == strategy.strategy_id
        natural = (
            (c.strategy_name == strategy.strategy_name)
            & (c.strategy_version == strategy.strategy_version)
            & (c.parameter_fingerprint == strategy.parameter_fingerprint)
        )
        # This preflight blocks visible unresolved reuse, not concurrent natural-key races.
        family = (c.strategy_name == strategy.strategy_name) & (
            c.strategy_version == strategy.strategy_version
        )
        if self._scope.rows(
            select(self._table).where(family & ~natural & ~pk), StrategyMapper.read
        ):
            if (
                self.get_by_id(strategy.strategy_id) is None
                and self.get_by_version(
                    strategy.strategy_name,
                    strategy.strategy_version,
                    strategy.parameter_fingerprint,
                )
                is None
            ):
                raise PersistenceValidationError("strategy version reuse requires approval")
        return self._scope.stage(self._table, values, StrategyMapper.read, strategy, pk | natural)


class _TradingSessionRepository:
    _table = cast(Table, TradingSession.__table__)

    def __init__(self, scope: _Scope) -> None:
        self._scope = scope

    def get_by_id(self, session_id: str) -> TradingSessionRecord | None:
        """Read by exact global ID."""
        self._scope.guard()
        return self._scope.one(
            self._table,
            self._table.c.session_id == check_text(session_id),
            TradingSessionMapper.read,
        )

    def get_for_exchange_day(self, exchange: str, day: date) -> TradingSessionRecord | None:
        """Reject ambiguous evidence, never choose the first row."""
        self._scope.guard()

        c = self._table.c
        return self._scope.one(
            self._table,
            (c.exchange == check_text(exchange)) & (c.trading_day == check_day(day)),
            TradingSessionMapper.read,
        )

    def insert_if_absent(
        self, session: TradingSessionRecord
    ) -> PersistenceOperationResult[TradingSessionRecord]:
        """Stage one immutable fact without committing."""
        self._scope.guard()
        values = TradingSessionMapper.bind(session)
        c = self._table.c
        pk = c.session_id == session.session_id
        existing = self.get_for_exchange_day(session.exchange, session.trading_day)
        if existing is not None and existing.session_id != session.session_id:
            return PersistenceOperationResult(Status.IDENTITY_CONFLICT)
        return self._scope.stage(self._table, values, TradingSessionMapper.read, session, pk)


@dataclass(frozen=True, slots=True)
class ReferenceRepositories:
    """Three narrowly typed ports sharing one caller-owned transaction."""

    instruments: InstrumentRepository
    strategies: StrategyRepository
    trading_sessions: TradingSessionRepository

    @classmethod
    def bind(
        cls, uow: UnitOfWork, backend: SQLAlchemyTransactionBackend
    ) -> "ReferenceRepositories":
        """Bind without opening or substituting a transaction."""
        scope = _Scope(uow, backend)
        return cls(
            _InstrumentRepository(scope),
            _StrategyRepository(scope),
            _TradingSessionRepository(scope),
        )
