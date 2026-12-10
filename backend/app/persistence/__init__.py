"""Pure-Python persistence contracts and transaction lifecycle primitives.

This package intentionally does not import SQLAlchemy, Psycopg, FastAPI, or
the QuantLab domain runtime. Concrete database adapters belong to later
implementation packages.
"""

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
]
