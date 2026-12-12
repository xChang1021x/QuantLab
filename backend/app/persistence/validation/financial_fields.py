"""Immutable financial storage policies for the approved P5 schema."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

DECIMAL_STORAGE_POLICY_VERSION: Final = "persistence-decimal-v1"
DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION: Final = DECIMAL_STORAGE_POLICY_VERSION
ACCOUNTING_PRECISION_POLICY_VERSION: Final = "decimal-v1"
_IDENTITY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")


class SignPolicy(StrEnum):
    """Sign rules that can be checked without transaction context."""

    ANY = "any"
    NON_NEGATIVE = "non_negative"
    POSITIVE = "positive"
    CONTEXT_REQUIRED = "context_required"


class ContextRequirement(StrEnum):
    """Existing record/transaction context needed beyond scalar validation."""

    NONE = "none"
    ACCOUNT_PROJECTION = "account_projection"
    CASH_RESERVATION = "cash_reservation"
    POSITION_RESERVATION = "position_reservation"
    LEDGER_ENTRY_TYPE = "ledger_entry_type"
    RISK_DECISION = "risk_decision"


@dataclass(frozen=True, slots=True)
class NumericStoragePolicy:
    """A fixed PostgreSQL NUMERIC precision/scale policy."""

    name: str
    precision: int
    scale: int
    version: str = DECIMAL_STORAGE_POLICY_VERSION

    def __post_init__(self) -> None:
        """Reject malformed or unknown storage policies at construction time."""

        if type(self.name) is not str or not _IDENTITY_PATTERN.fullmatch(self.name):
            raise ValueError("storage policy name must be a lowercase identity")
        if type(self.precision) is not int or isinstance(self.precision, bool):
            raise TypeError("storage policy precision must be an int")
        if type(self.scale) is not int or isinstance(self.scale, bool):
            raise TypeError("storage policy scale must be an int")
        if self.precision <= 0:
            raise ValueError("storage policy precision must be positive")
        if self.scale < 0 or self.scale > self.precision:
            raise ValueError("storage policy scale must be between zero and precision")
        if self.version != DECIMAL_STORAGE_POLICY_VERSION:
            raise ValueError(f"unsupported Decimal storage policy version: {self.version}")

    @property
    def is_approved_production_policy(self) -> bool:
        """Return whether this structure is one of the frozen production policies."""

        return (self.name, self.precision, self.scale) in {
            ("numeric-38-10", 38, 10),
            ("numeric-12-6-bps", 12, 6),
        }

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
    context_requirement: ContextRequirement = ContextRequirement.NONE

    def __post_init__(self) -> None:
        """Validate field metadata so malformed policies cannot enter the registry."""

        if type(self.table_name) is not str or not _IDENTITY_PATTERN.fullmatch(self.table_name):
            raise ValueError("field table name must be a lowercase identity")
        if type(self.field_name) is not str or not _IDENTITY_PATTERN.fullmatch(self.field_name):
            raise ValueError("field name must be a lowercase identity")
        if not isinstance(self.storage_policy, NumericStoragePolicy):
            raise TypeError("field storage_policy must be NumericStoragePolicy")
        if not self.storage_policy.is_approved_production_policy:
            raise ValueError("field policy must use an approved production storage policy")
        if type(self.nullable) is not bool:
            raise TypeError("field nullable must be bool")
        if type(self.sign_policy) is not SignPolicy:
            raise TypeError("field sign_policy must be SignPolicy")
        if type(self.context_required) is not bool:
            raise TypeError("field context_required must be bool")
        if type(self.context_requirement) is not ContextRequirement:
            raise TypeError("field context_requirement must be ContextRequirement")
        if self.context_required != (self.context_requirement is not ContextRequirement.NONE):
            raise ValueError("context_required does not match context_requirement")
        if self.sign_policy is SignPolicy.CONTEXT_REQUIRED and not self.context_required:
            raise ValueError("context-required sign policy needs context metadata")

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
    context_requirement: ContextRequirement = ContextRequirement.NONE,
) -> FinancialFieldPolicy:
    """Create one field policy using the frozen financial numeric policy."""

    return FinancialFieldPolicy(
        table_name=table_name,
        field_name=field_name,
        storage_policy=FINANCIAL_NUMERIC_POLICY,
        nullable=nullable,
        sign_policy=sign_policy,
        context_required=context_requirement is not ContextRequirement.NONE,
        context_requirement=context_requirement,
    )


_POLICIES: tuple[FinancialFieldPolicy, ...] = (
    _field("paper_account_snapshots", "cash_balance", SignPolicy.NON_NEGATIVE),
    _field(
        "paper_account_snapshots",
        "total_reserved_cash",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.ACCOUNT_PROJECTION,
    ),
    _field("paper_accounts", "cash_balance", SignPolicy.NON_NEGATIVE),
    _field(
        "paper_accounts",
        "total_reserved_cash",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.ACCOUNT_PROJECTION,
    ),
    _field("paper_cash_reservations", "original_amount", SignPolicy.POSITIVE),
    _field(
        "paper_cash_reservations",
        "remaining_amount",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.CASH_RESERVATION,
    ),
    _field("paper_fills", "reference_price", SignPolicy.POSITIVE),
    _field("paper_fills", "execution_price", SignPolicy.POSITIVE),
    _field("paper_fills", "quantity", SignPolicy.POSITIVE),
    _field("paper_fills", "commission", SignPolicy.NON_NEGATIVE),
    _field(
        "paper_ledger_entries",
        "quantity_delta",
        SignPolicy.CONTEXT_REQUIRED,
        context_requirement=ContextRequirement.LEDGER_ENTRY_TYPE,
    ),
    _field(
        "paper_ledger_entries",
        "cash_delta",
        SignPolicy.CONTEXT_REQUIRED,
        context_requirement=ContextRequirement.LEDGER_ENTRY_TYPE,
    ),
    _field(
        "paper_ledger_entries",
        "fee_delta",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.LEDGER_ENTRY_TYPE,
    ),
    _field(
        "paper_ledger_entries",
        "realized_pnl_delta",
        SignPolicy.CONTEXT_REQUIRED,
        context_requirement=ContextRequirement.LEDGER_ENTRY_TYPE,
    ),
    _field(
        "paper_ledger_entries",
        "cost_basis_delta",
        SignPolicy.CONTEXT_REQUIRED,
        context_requirement=ContextRequirement.LEDGER_ENTRY_TYPE,
    ),
    _field(
        "paper_ledger_entries",
        "sold_cost_basis",
        SignPolicy.NON_NEGATIVE,
        nullable=True,
        context_requirement=ContextRequirement.LEDGER_ENTRY_TYPE,
    ),
    _field("paper_orders", "quantity", SignPolicy.POSITIVE),
    _field("paper_position_reservations", "original_quantity", SignPolicy.POSITIVE),
    _field(
        "paper_position_reservations",
        "remaining_quantity",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.POSITION_RESERVATION,
    ),
    _field("paper_positions", "quantity", SignPolicy.NON_NEGATIVE),
    _field(
        "paper_positions",
        "reserved_quantity",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.ACCOUNT_PROJECTION,
    ),
    _field(
        "paper_positions",
        "cost_basis",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.ACCOUNT_PROJECTION,
    ),
    _field("paper_strategy_positions", "quantity", SignPolicy.NON_NEGATIVE),
    _field(
        "paper_strategy_positions",
        "reserved_quantity",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.ACCOUNT_PROJECTION,
    ),
    _field(
        "paper_strategy_positions",
        "cost_basis",
        SignPolicy.NON_NEGATIVE,
        context_requirement=ContextRequirement.ACCOUNT_PROJECTION,
    ),
    _field(
        "risk_decisions",
        "quantity",
        SignPolicy.POSITIVE,
        nullable=True,
        context_requirement=ContextRequirement.RISK_DECISION,
    ),
    _field(
        "risk_decisions",
        "execution_price",
        SignPolicy.POSITIVE,
        nullable=True,
        context_requirement=ContextRequirement.RISK_DECISION,
    ),
    _field(
        "risk_decisions",
        "notional",
        SignPolicy.NON_NEGATIVE,
        nullable=True,
        context_requirement=ContextRequirement.RISK_DECISION,
    ),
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
    "ContextRequirement",
    "DECIMAL_STORAGE_POLICY_VERSION",
    "DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION",
    "FINANCIAL_FIELD_POLICIES",
    "FINANCIAL_FIELD_POLICY_REGISTRY",
    "FINANCIAL_NUMERIC_POLICY",
    "FinancialFieldPolicy",
    "NumericStoragePolicy",
    "SignPolicy",
    "get_financial_field_policy",
]
