"""Small immutable values shared by the persistence contracts."""

from dataclasses import dataclass
from enum import StrEnum
from typing import TypeVar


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
        if not self.values:
            raise ValueError("persistence identity cannot be empty")
        if any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in self.values
        ):
            raise ValueError("persistence identity keys and values must be strings")
        if any(not key or not value for key, value in self.values):
            raise ValueError("persistence identity keys and values cannot be blank")
        if any(
            key != key.strip() or value != value.strip()
            for key, value in self.values
        ):
            raise ValueError("persistence identity cannot contain surrounding whitespace")
        if len({key for key, _ in self.values}) != len(self.values):
            raise ValueError("persistence identity keys must be unique")
        object.__setattr__(self, "values", tuple(sorted(self.values)))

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
