"""Lifecycle guard for future SQLAlchemy repositories."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, TypeVar, cast

from sqlalchemy.engine import Result
from sqlalchemy.sql import Executable

from backend.app.persistence.adapters.sqlalchemy_transaction import (
    SQLAlchemyTransactionBackend,
)
from backend.app.persistence.errors import PersistenceError
from backend.app.persistence.mappers import require_immutable_value
from backend.app.persistence.unit_of_work import UnitOfWork

T = TypeVar("T")


class SQLAlchemyRepositoryBase:
    """Bind a future repository to exactly one active UoW/backend pair.

    This class deliberately contains no entity CRUD or public Session access.
    """

    def __init__(
        self,
        unit_of_work: UnitOfWork,
        backend: SQLAlchemyTransactionBackend,
    ) -> None:
        if unit_of_work.backend is not backend:
            raise ValueError("repository backend does not belong to the Unit of Work")
        self._unit_of_work = unit_of_work
        self._backend = backend

    def assert_usable(self) -> None:
        """Validate lifecycle and ownership at every operation boundary."""

        self._unit_of_work.assert_backend_owned(self._backend)

    def _execute(
        self,
        statement: Executable,
        parameters: Mapping[str, Any] | None = None,
    ) -> Result[Any]:
        """Execute an internal statement; its Result must be consumed immediately."""

        self.assert_usable()
        try:
            return self._backend._execute(statement, parameters)
        except PersistenceError as exc:
            self._unit_of_work.record_operation_failure(exc)
            raise

    def fetch_scalar(
        self,
        statement: Executable,
        parameters: Mapping[str, Any] | None = None,
    ) -> object | None:
        """Materialize one scalar and close the SQLAlchemy Result in-scope."""

        result = self._execute(statement, parameters)
        try:
            value = result.scalar_one_or_none()
            return require_immutable_value(value, field_name="scalar result")
        except BaseException as exc:
            self._unit_of_work.record_operation_failure(exc, phase="RESULT_MAPPING")
            raise
        finally:
            result.close()

    def execute_write(
        self,
        statement: Executable,
        parameters: Mapping[str, Any] | None = None,
    ) -> int:
        """Execute an internal DML statement and return rowcount only."""

        result = self._execute(statement, parameters)
        try:
            return int(getattr(result, "rowcount", 0))
        finally:
            result.close()

    def fetch_rows(
        self,
        statement: Executable,
        parameters: Mapping[str, Any] | None = None,
    ) -> tuple[tuple[object, ...], ...]:
        """Materialize immutable scalar rows and close the Result in-scope."""

        result = self._execute(statement, parameters)
        try:
            rows = tuple(tuple(row) for row in result.fetchall())
            for row_index, row in enumerate(rows):
                for column_index, value in enumerate(row):
                    require_immutable_value(
                        value,
                        field_name=f"row[{row_index}][{column_index}]",
                    )
            return rows
        except BaseException as exc:
            self._unit_of_work.record_operation_failure(exc, phase="RESULT_MAPPING")
            raise
        finally:
            result.close()

    def run(self, operation: Callable[[], T]) -> T:
        """Run an internal operation and validate its immutable return value."""

        self.assert_usable()
        try:
            return cast(
                T,
                require_immutable_value(
                    operation(), field_name="repository operation result"
                ),
            )
        except BaseException as exc:
            self._unit_of_work.record_operation_failure(exc)
            raise


__all__ = ["SQLAlchemyRepositoryBase"]
