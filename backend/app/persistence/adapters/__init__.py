"""Explicit SQLAlchemy persistence adapters."""

from backend.app.persistence.adapters.sqlalchemy_transaction import (
    SQLAlchemyTransactionBackend,
)

__all__ = ["SQLAlchemyTransactionBackend"]
