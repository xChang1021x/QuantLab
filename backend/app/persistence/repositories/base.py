"""Lifecycle guard for future SQLAlchemy repositories."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, TypeVar

from sqlalchemy.engine import Result
from sqlalchemy.sql import Executable

from backend.app.persistence.adapters.sqlalchemy_transaction import (
    SQLAlchemyTransactionBackend,
)
from backend.app.persistence.errors import PersistenceError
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

    def execute(
        self,
        statement: Executable,
        parameters: Mapping[str, Any] | None = None,
    ) -> Result[Any]:
        """Execute one guarded statement without exposing a raw Session."""

        self.assert_usable()
        try:
            return self._backend.execute(statement, parameters)
        except PersistenceError as exc:
            self._unit_of_work.record_operation_failure(exc)
            raise

    def run(self, operation: Callable[[], T]) -> T:
        """Run a repository-owned operation and poison the UoW on failure."""

        self.assert_usable()
        try:
            return operation()
        except BaseException as exc:
            self._unit_of_work.record_operation_failure(exc)
            raise


__all__ = ["SQLAlchemyRepositoryBase"]
