"""Database-independent persistence validation contracts."""

from backend.app.persistence.validation.decimal import (
    EXPECTED_VALUE_UNSPECIFIED,
    validate_decimal,
    validate_decimal_readback,
    validate_financial_field,
)
from backend.app.persistence.validation.financial_fields import (
    ACCOUNTING_PRECISION_POLICY_VERSION,
    BPS_POLICY,
    DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION,
    DECIMAL_STORAGE_POLICY_VERSION,
    FINANCIAL_FIELD_POLICIES,
    FINANCIAL_FIELD_POLICY_REGISTRY,
    FINANCIAL_NUMERIC_POLICY,
    ContextRequirement,
    FinancialFieldPolicy,
    NumericStoragePolicy,
    SignPolicy,
    get_financial_field_policy,
)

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
    "validate_decimal",
    "validate_decimal_readback",
    "validate_financial_field",
    "EXPECTED_VALUE_UNSPECIFIED",
]
