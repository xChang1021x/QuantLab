"""Small immutable values shared by the persistence contracts."""

from dataclasses import dataclass, fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum, StrEnum
from typing import TypeVar
from uuid import UUID


class RepositoryOperationStatus(StrEnum):
    """Outcome vocabulary for work performed inside the current UoW."""

    STAGED = "STAGED"
    DUPLICATE_SAME_CONTENT = "DUPLICATE_SAME_CONTENT"
    IDENTITY_CONFLICT = "IDENTITY_CONFLICT"
    NOT_FOUND = "NOT_FOUND"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    INTEGRITY_FAILURE = "INTEGRITY_FAILURE"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"
    UNKNOWN_COMMIT = "UNKNOWN_COMMIT"


@dataclass(frozen=True, slots=True)
class PersistenceIdentity:
    """Normalized immutable identity supplied by an application service."""

    values: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        try:
            pairs = tuple(self.values)
        except TypeError as exc:
            raise ValueError("persistence identity pairs must be iterable") from exc
        normalized: list[tuple[str, str]] = []
        if not pairs:
            raise ValueError("persistence identity cannot be empty")
        for pair in pairs:
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                raise ValueError("persistence identity pairs must contain two values")
            key, value = pair
            if not isinstance(key, str) or not isinstance(value, str):
                raise ValueError("persistence identity keys and values must be strings")
            if not key or not value:
                raise ValueError("persistence identity keys and values cannot be blank")
            if key != key.strip() or value != value.strip():
                raise ValueError("persistence identity cannot contain surrounding whitespace")
            normalized.append((key, value))
        if len({key for key, _ in normalized}) != len(normalized):
            raise ValueError("persistence identity keys must be unique")
        object.__setattr__(self, "values", tuple(sorted(normalized)))

    @classmethod
    def from_pairs(cls, **values: str) -> "PersistenceIdentity":
        """Build a deterministic identity from string keyword values."""

        return cls(tuple(values.items()))


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class PersistenceOperationResult[T]:
    """Immutable repository result; STAGED is not a durable commit."""

    status: RepositoryOperationStatus
    value: T | None = None
    identity: PersistenceIdentity | None = None

    def __post_init__(self) -> None:
        if type(self.status) is not RepositoryOperationStatus:
            raise TypeError("operation status must be RepositoryOperationStatus")
        if self.identity is not None and not isinstance(self.identity, PersistenceIdentity):
            raise TypeError("operation identity must be PersistenceIdentity")
        _require_contract_value(self.value, field_name="operation.value")


@dataclass(frozen=True, slots=True)
class PersistenceRecord:
    """Immutable adapter DTO; concrete domain mapping remains future work."""

    record_type: str
    identity: PersistenceIdentity
    content_digest: str
    account_id: str | None = None

    def __post_init__(self) -> None:
        if type(self.record_type) is not str or not self.record_type.strip():
            raise ValueError("record_type cannot be blank")
        if type(self.content_digest) is not str or not self.content_digest.strip():
            raise ValueError("content_digest cannot be blank")
        if not isinstance(self.identity, PersistenceIdentity):
            raise TypeError("identity must be PersistenceIdentity")
        if self.account_id is not None:
            if (
                type(self.account_id) is not str
                or not self.account_id
                or self.account_id != self.account_id.strip()
            ):
                raise ValueError("account_id cannot be blank or padded")


def _require_contract_value(
    value: object, *, field_name: str, seen: set[int] | None = None
) -> None:
    """Validate the closed immutable value vocabulary used by public DTOs."""

    if value is None or type(value) in {bool, int, str, bytes, Decimal, UUID, date, datetime}:
        return
    if isinstance(value, Enum):
        return
    if isinstance(value, tuple):
        active = set() if seen is None else seen
        value_id = id(value)
        if value_id in active:
            raise TypeError(f"{field_name} cannot contain a cycle")
        active.add(value_id)
        try:
            for index, item in enumerate(value):
                _require_contract_value(item, field_name=f"{field_name}[{index}]", seen=active)
        finally:
            active.remove(value_id)
        return
    if is_dataclass(value) and getattr(type(value), "__dataclass_params__", None) is not None:
        params = getattr(type(value), "__dataclass_params__", None)
        if not getattr(params, "frozen", False):
            raise TypeError(f"{field_name} must be an immutable DTO")
        active = set() if seen is None else seen
        value_id = id(value)
        if value_id in active:
            raise TypeError(f"{field_name} cannot contain a cycle")
        active.add(value_id)
        try:
            for item in fields(value):
                _require_contract_value(
                    getattr(value, item.name),
                    field_name=f"{field_name}.{item.name}",
                    seen=active,
                )
        finally:
            active.remove(value_id)
        return
    raise TypeError(f"{field_name} has an unsupported mutable or opaque type")
