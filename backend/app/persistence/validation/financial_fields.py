"""Immutable financial storage policies for the approved P5 schema."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

DECIMAL_STORAGE_POLICY_VERSION: Final = "persistence-decimal-v1"
ACCOUNTING_PRECISION_POLICY_VERSION: Final = "decimal-v1"


class SignPolicy(StrEnum):
    """Sign rules that can be checked without transaction context."""

    ANY = "any"
    NON_NEGATIVE = "non_negative"
    POSITIVE = "positive"
    CONTEXT_REQUIRED = "context_required"


@dataclass(frozen=True, slots=True)
class NumericStoragePolicy:
    """A fixed PostgreSQL NUMERIC precision/scale policy."""

    name: str
    precision: int
    scale: int
    version: str = DECIMAL_STORAGE_POLICY_VERSION

    @property
    def integer_digits(self) -> int:
        """Return the number of digits available before the decimal point."""

        return self.precision - self.scale


@dataclass(frozen=True, slots=True)
class FinancialFieldPolicy:
    """Immutable metadata for one registered financial column."""

    table_name: str
    field_name: str
    storage_policy: NumericStoragePolicy
    nullable: bool
    sign_policy: SignPolicy
    context_required: bool = False

    @property
    def precision(self) -> int:
        """Return the column precision."""

        return self.storage_policy.precision

    @property
    def scale(self) -> int:
        """Return the column scale."""

        return self.storage_policy.scale

    @property
    def policy_version(self) -> str:
        """Return the Decimal storage policy identity."""

        return self.storage_policy.version

    @property
    def identity(self) -> str:
        """Return the stable table/column registry identity."""

        return f"{self.table_name}.{self.field_name}"


FINANCIAL_NUMERIC_POLICY: Final = NumericStoragePolicy(
    name="numeric-38-10",
    precision=38,
    scale=10,
)
BPS_POLICY: Final = NumericStoragePolicy(
    name="numeric-12-6-bps",
    precision=12,
    scale=6,
)


def _field(
    table_name: str,
    field_name: str,
    sign_policy: SignPolicy,
    *,
    nullable: bool = False,
    context_required: bool = False,
) -> FinancialFieldPolicy:
    """Create one field policy using the frozen financial numeric policy."""

    return FinancialFieldPolicy(
        table_name=table_name,
        field_name=field_name,
        storage_policy=FINANCIAL_NUMERIC_POLICY,
        nullable=nullable,
        sign_policy=sign_policy,
        context_required=context_required,
    )


_POLICIES: tuple[FinancialFieldPolicy, ...] = (
    _field("paper_account_snapshots", "cash_balance", SignPolicy.NON_NEGATIVE),
    _field("paper_account_snapshots", "total_reserved_cash", SignPolicy.NON_NEGATIVE),
    _field("paper_accounts", "cash_balance", SignPolicy.NON_NEGATIVE),
    _field("paper_accounts", "total_reserved_cash", SignPolicy.NON_NEGATIVE),
    _field("paper_cash_reservations", "original_amount", SignPolicy.POSITIVE),
    _field("paper_cash_reservations", "remaining_amount", SignPolicy.NON_NEGATIVE),
    _field("paper_fills", "reference_price", SignPolicy.POSITIVE),
    _field("paper_fills", "execution_price", SignPolicy.POSITIVE),
    _field("paper_fills", "quantity", SignPolicy.POSITIVE),
    _field("paper_fills", "commission", SignPolicy.NON_NEGATIVE),
    _field(
        "paper_ledger_entries",
        "quantity_delta",
        SignPolicy.CONTEXT_REQUIRED,
        context_required=True,
    ),
    _field(
        "paper_ledger_entries",
        "cash_delta",
        SignPolicy.CONTEXT_REQUIRED,
        context_required=True,
    ),
    _field("paper_ledger_entries", "fee_delta", SignPolicy.NON_NEGATIVE),
    _field(
        "paper_ledger_entries",
        "realized_pnl_delta",
        SignPolicy.CONTEXT_REQUIRED,
        context_required=True,
    ),
    _field(
        "paper_ledger_entries",
        "cost_basis_delta",
        SignPolicy.CONTEXT_REQUIRED,
        context_required=True,
    ),
    _field(
        "paper_ledger_entries",
        "sold_cost_basis",
        SignPolicy.NON_NEGATIVE,
        nullable=True,
    ),
    _field("paper_orders", "quantity", SignPolicy.POSITIVE),
    _field("paper_position_reservations", "original_quantity", SignPolicy.POSITIVE),
    _field("paper_position_reservations", "remaining_quantity", SignPolicy.NON_NEGATIVE),
    _field("paper_positions", "quantity", SignPolicy.NON_NEGATIVE),
    _field("paper_positions", "reserved_quantity", SignPolicy.NON_NEGATIVE),
    _field("paper_positions", "cost_basis", SignPolicy.NON_NEGATIVE),
    _field("paper_strategy_positions", "quantity", SignPolicy.NON_NEGATIVE),
    _field("paper_strategy_positions", "reserved_quantity", SignPolicy.NON_NEGATIVE),
    _field("paper_strategy_positions", "cost_basis", SignPolicy.NON_NEGATIVE),
    _field("risk_decisions", "quantity", SignPolicy.POSITIVE, nullable=True),
    _field("risk_decisions", "execution_price", SignPolicy.POSITIVE, nullable=True),
    _field("risk_decisions", "notional", SignPolicy.NON_NEGATIVE, nullable=True),
)


FINANCIAL_FIELD_POLICY_REGISTRY: Final = _POLICIES
FINANCIAL_FIELD_POLICIES: Final[Mapping[str, FinancialFieldPolicy]] = MappingProxyType(
    {policy.identity: policy for policy in _POLICIES}
)


def get_financial_field_policy(table_name: str, field_name: str) -> FinancialFieldPolicy:
    """Return a registered field or raise a clear validation error."""

    from backend.app.persistence.errors import PersistenceValidationError

    identity = f"{table_name}.{field_name}"
    try:
        return FINANCIAL_FIELD_POLICIES[identity]
    except KeyError as exc:
        raise PersistenceValidationError(
            f"unknown financial field policy: {identity}"
        ) from exc


__all__ = [
    "ACCOUNTING_PRECISION_POLICY_VERSION",
    "BPS_POLICY",
    "DECIMAL_STORAGE_POLICY_VERSION",
    "FINANCIAL_FIELD_POLICIES",
    "FINANCIAL_FIELD_POLICY_REGISTRY",
    "FINANCIAL_NUMERIC_POLICY",
    "FinancialFieldPolicy",
    "NumericStoragePolicy",
    "SignPolicy",
    "get_financial_field_policy",
]
