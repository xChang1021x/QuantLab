"""Public-value boundary checks for future Repository mappers."""

from __future__ import annotations

from dataclasses import is_dataclass
from typing import TypeGuard

from sqlalchemy.engine import Connection, Result
from sqlalchemy.orm import Session

from backend.app.persistence.errors import PersistenceIntegrityError


def _is_frozen_dataclass(value: object) -> bool:
    if not is_dataclass(value):
        return False
    params = getattr(type(value), "__dataclass_params__", None)
    return bool(params is not None and getattr(params, "frozen", False))


def require_immutable_value(value: object, *, field_name: str = "value") -> object:
    """Reject ORM/session/result escapes from a mapper public boundary."""

    if isinstance(value, (Session, Connection, Result)):
        raise PersistenceIntegrityError(f"{field_name} cannot expose a SQLAlchemy resource")
    if isinstance(value, (dict, list, set, bytearray)):
        raise PersistenceIntegrityError(f"{field_name} cannot expose a mutable container")
    if is_dataclass(value) and not _is_frozen_dataclass(value):
        raise PersistenceIntegrityError(f"{field_name} must be an immutable DTO")
    if isinstance(value, tuple):
        for index, item in enumerate(value):
            require_immutable_value(item, field_name=f"{field_name}[{index}]")
    return value


def is_immutable_dto(value: object) -> TypeGuard[object]:
    """Return whether a value is suitable for a public mapper result."""

    try:
        require_immutable_value(value)
    except PersistenceIntegrityError:
        return False
    return True


__all__ = ["is_immutable_dto", "require_immutable_value"]
