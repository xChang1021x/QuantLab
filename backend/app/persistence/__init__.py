"""Pure-Python persistence contracts and transaction lifecycle primitives.

This package intentionally does not import SQLAlchemy, Psycopg, FastAPI, or
the QuantLab domain runtime. Concrete database adapters belong to later
implementation packages.
"""

from backend.app.persistence.identity import (
    IDENTITY_CONTRACT_VERSION,
    PersistenceDigest,
    compute_persistence_digest,
)
from backend.app.persistence.serialization import (
    CANONICAL_SERIALIZER_VERSION,
    CanonicalPersistenceSerializer,
    canonical_bytes,
    canonical_json,
    canonical_payload,
)
from backend.app.persistence.unit_of_work import (
    CleanupDiagnostic,
    CommitReceipt,
    CommitReceiptOutcome,
    ErrorEvidence,
    ResourceLifecycle,
    TransactionBackend,
    TransactionBackendFactory,
    TransactionOutcome,
    UnitOfWork,
)
from backend.app.persistence.validation import (
    ACCOUNTING_PRECISION_POLICY_VERSION,
    BPS_POLICY,
    DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION,
    DECIMAL_STORAGE_POLICY_VERSION,
    EXPECTED_VALUE_UNSPECIFIED,
    FINANCIAL_FIELD_POLICIES,
    FINANCIAL_FIELD_POLICY_REGISTRY,
    FINANCIAL_NUMERIC_POLICY,
    ContextRequirement,
    FinancialFieldPolicy,
    NumericStoragePolicy,
    SignPolicy,
    get_financial_field_policy,
    validate_decimal,
    validate_decimal_readback,
    validate_financial_field,
)

__all__ = [
    "CleanupDiagnostic",
    "CommitReceipt",
    "CommitReceiptOutcome",
    "ErrorEvidence",
    "ResourceLifecycle",
    "TransactionBackend",
    "TransactionBackendFactory",
    "TransactionOutcome",
    "UnitOfWork",
    "ACCOUNTING_PRECISION_POLICY_VERSION",
    "BPS_POLICY",
    "ContextRequirement",
    "CANONICAL_SERIALIZER_VERSION",
    "CanonicalPersistenceSerializer",
    "DECIMAL_STORAGE_POLICY_VERSION",
    "DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION",
    "FINANCIAL_FIELD_POLICIES",
    "FINANCIAL_FIELD_POLICY_REGISTRY",
    "FINANCIAL_NUMERIC_POLICY",
    "FinancialFieldPolicy",
    "IDENTITY_CONTRACT_VERSION",
    "NumericStoragePolicy",
    "PersistenceDigest",
    "SignPolicy",
    "canonical_bytes",
    "canonical_json",
    "canonical_payload",
    "compute_persistence_digest",
    "get_financial_field_policy",
    "EXPECTED_VALUE_UNSPECIFIED",
    "validate_decimal",
    "validate_decimal_readback",
    "validate_financial_field",
]
