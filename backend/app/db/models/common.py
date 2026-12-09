"""Shared SQLAlchemy column types and constraint helpers for P5 models."""

from __future__ import annotations

from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Numeric, Text
from sqlalchemy.dialects.postgresql import JSONB


def financial_numeric() -> Numeric[Any]:
    """Return the approved fixed-scale PostgreSQL financial type."""

    return Numeric(precision=38, scale=10, asdecimal=True)


def bps_numeric() -> Numeric[Any]:
    """Return the approved fixed-scale PostgreSQL basis-point type."""

    return Numeric(precision=12, scale=6, asdecimal=True)


def utc_datetime() -> DateTime:
    """Return a timezone-aware timestamp mapping."""

    return DateTime(timezone=True)


def non_empty_check(column: str, name: str) -> CheckConstraint:
    """Build a database check for a non-blank text identity."""

    return CheckConstraint(f"length(trim({column})) > 0", name=name)


def finite_numeric_check(column: str, name: str, *, nullable: bool = False) -> CheckConstraint:
    """Reject PostgreSQL NUMERIC NaN and infinity values.

    Nullable financial columns retain their existing NULL semantics while
    rejecting all non-finite numeric sentinels.
    """

    finite_values = "'NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric"
    expression = f"{column} IS NULL OR {column} NOT IN ({finite_values})" if nullable else (
        f"{column} NOT IN ({finite_values})"
    )
    return CheckConstraint(expression, name=name)


__all__ = [
    "BigInteger",
    "JSONB",
    "Text",
    "bps_numeric",
    "financial_numeric",
    "finite_numeric_check",
    "non_empty_check",
    "utc_datetime",
]
