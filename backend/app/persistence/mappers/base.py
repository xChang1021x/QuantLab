"""Public-value boundary checks for future Repository mappers."""

from __future__ import annotations

from typing import TypeGuard

from sqlalchemy.engine import Connection, Result
from sqlalchemy.orm import Session

from backend.app.persistence.contracts.dtos import _require_contract_value
from backend.app.persistence.errors import PersistenceIntegrityError


def require_immutable_value(value: object, *, field_name: str = "value") -> object:
    """Accept only the closed immutable DTO vocabulary at a mapper boundary."""

    if isinstance(value, (Session, Connection, Result)):
        raise PersistenceIntegrityError(f"{field_name} cannot expose a SQLAlchemy resource")
    try:
        _require_contract_value(value, field_name=field_name)
    except TypeError as exc:
        raise PersistenceIntegrityError(str(exc)) from exc
    return value


def is_immutable_dto(value: object) -> TypeGuard[object]:
    """Return whether a value is suitable for a public mapper result."""

    try:
        require_immutable_value(value)
    except PersistenceIntegrityError:
        return False
    return True


__all__ = ["is_immutable_dto", "require_immutable_value"]
