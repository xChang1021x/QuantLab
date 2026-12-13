"""Composition-root factory for SQLAlchemy Unit of Work instances."""

from __future__ import annotations

from backend.app.persistence.adapters.sqlalchemy_transaction import (
    SessionFactory,
    SQLAlchemyTransactionBackend,
)
from backend.app.persistence.contracts.dtos import PersistenceIdentity
from backend.app.persistence.unit_of_work import UnitOfWork


class SQLAlchemyUnitOfWorkFactory:
    """Create independent UoWs from an explicitly injected Session factory."""

    def __init__(self, *, session_factory: SessionFactory) -> None:
        if not callable(session_factory):
            raise TypeError("session_factory must be callable")
        self._session_factory = session_factory

    def create(
        self,
        *,
        correlation_identity: PersistenceIdentity | None = None,
    ) -> UnitOfWork:
        """Create one fresh backend and one fresh Unit of Work."""

        session = self._session_factory()
        backend = SQLAlchemyTransactionBackend(session)
        return UnitOfWork(backend, correlation_identity=correlation_identity)


__all__ = ["SQLAlchemyUnitOfWorkFactory"]
