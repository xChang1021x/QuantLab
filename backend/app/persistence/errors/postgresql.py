"""Structured PostgreSQL/SQLAlchemy error translation.

Only structured driver attributes are inspected. Exception text and SQL
parameters are intentionally never parsed or copied into diagnostics.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace

from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError

from backend.app.persistence.errors import (
    CommitUnknownError,
    PersistenceDiagnostic,
    PersistenceError,
    PersistenceUnavailableError,
    TransactionFailureError,
    build_sqlstate_error,
)

_SAFE_IDENTITY_KEYS = frozenset(
    {
        "account_id",
        "command_id",
        "order_id",
        "fill_id",
        "ledger_entry_id",
        "reservation_id",
        "attempt_id",
        "strategy_run_id",
        "instrument_id",
    }
)
_SQLSTATE_PATTERN = re.compile(r"^[0-9A-Z]{5}$")


def _safe_text(value: object) -> str | None:
    """Keep only short identifier-like driver metadata."""

    if not isinstance(value, str) or not value or len(value) > 128:
        return None
    if any(character in value for character in ("\r", "\n", "\x00")):
        return None
    return value


def _sqlstate(exc: BaseException) -> str | None:
    """Read SQLSTATE from structured DBAPI attributes only."""

    original: object = exc.orig if isinstance(exc, DBAPIError) else exc
    value = getattr(original, "sqlstate", None)
    if not isinstance(value, str):
        value = getattr(original, "pgcode", None)
    if not isinstance(value, str) or not _SQLSTATE_PATTERN.fullmatch(value):
        return None
    return value


def _diagnostic_attributes(exc: BaseException) -> tuple[str | None, str | None, str | None]:
    original: object = exc.orig if isinstance(exc, DBAPIError) else exc
    diagnostic = getattr(original, "diag", None)
    if diagnostic is None:
        return None, None, None
    return (
        _safe_text(getattr(diagnostic, "constraint_name", None)),
        _safe_text(getattr(diagnostic, "table_name", None)),
        _safe_text(getattr(diagnostic, "schema_name", None)),
    )


def _safe_identity(
    business_identity: Iterable[tuple[str, str]],
) -> tuple[tuple[str, str], ...]:
    """Retain only explicitly approved identity fields."""

    values: list[tuple[str, str]] = []
    seen_keys: set[str] = set()
    for pair in business_identity:
        if not isinstance(pair, tuple) or len(pair) != 2:
            continue
        key, value = pair
        if key in seen_keys:
            continue
        seen_keys.add(key)
        if (
            key in _SAFE_IDENTITY_KEYS
            and isinstance(value, str)
            and 0 < len(value) <= 128
            and not any(character in value for character in ("\r", "\n", "\x00"))
        ):
            values.append((key, value))
    return tuple(sorted(values))


def adapt_postgresql_error(
    exc: BaseException,
    *,
    phase: str,
    business_identity: Iterable[tuple[str, str]] = (),
    commit_uncertain: bool = False,
    rollback_confirmed: bool = False,
) -> PersistenceError:
    """Translate a SQLAlchemy/DBAPI failure into a safe typed error.

    ``commit_uncertain`` takes precedence over SQLSTATE classification because
    an error after COMMIT was initiated cannot prove that the transaction was
    not applied.
    """

    if not isinstance(exc, Exception):
        raise exc
    state = _sqlstate(exc)
    constraint, table, schema = _diagnostic_attributes(exc)
    connection_invalidated = isinstance(exc, DBAPIError) and exc.connection_invalidated
    supplied = exc.diagnostic if isinstance(exc, PersistenceError) else None
    if supplied is not None:
        diagnostic = replace(
            supplied,
            transaction_phase=phase,
            rollback_confirmed=rollback_confirmed and not commit_uncertain,
            commit_uncertain=commit_uncertain or supplied.commit_uncertain,
            original_exception_type=type(exc).__name__,
        )
    else:
        diagnostic = PersistenceDiagnostic(
            transaction_phase=phase,
            sqlstate=state,
            constraint_name=constraint,
            table_name=table,
            schema_name=schema,
            business_identity=_safe_identity(business_identity),
            rollback_confirmed=rollback_confirmed and not commit_uncertain,
            commit_uncertain=commit_uncertain,
            original_exception_type=type(exc).__name__,
        )
    effective_commit_uncertain = commit_uncertain or (
        diagnostic.commit_uncertain if supplied is not None else False
    )
    if effective_commit_uncertain:
        return CommitUnknownError(
            "database commit result is unknown and requires reconciliation",
            diagnostic=diagnostic,
        )
    if isinstance(exc, PersistenceError):
        return exc
    if state is not None:
        return build_sqlstate_error(
            state,
            "PostgreSQL operation failed",
            diagnostic=diagnostic,
        )
    if connection_invalidated or isinstance(exc, OperationalError):
        return PersistenceUnavailableError(
            "PostgreSQL connection is unavailable",
            diagnostic=diagnostic,
        )
    if isinstance(exc, IntegrityError):
        return TransactionFailureError(
            "PostgreSQL integrity failure without SQLSTATE",
            diagnostic=diagnostic,
        )
    return TransactionFailureError("PostgreSQL operation failed", diagnostic=diagnostic)


__all__ = ["adapt_postgresql_error"]
