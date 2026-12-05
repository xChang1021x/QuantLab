"""Error taxonomy for the paper-trading boundary.

The exceptions classify contract failures only.  They do not perform retries,
state changes, database writes, or order execution.
"""


class PaperError(Exception):
    """Base class for paper-trading contract errors."""


class ValidationError(PaperError, ValueError):
    """An input value violates a local domain validation rule."""


class ContractViolation(PaperError):
    """A caller violates a cross-object or temporal contract."""


class DuplicateIdentityError(PaperError):
    """An already processed identity was submitted again."""


class IdentityConflictError(PaperError):
    """An identity was reused with content different from the original."""


class StaleDataError(PaperError):
    """A data item is outside the caller's approved freshness boundary."""


class InvalidStateError(PaperError):
    """An operation is not valid for the current lifecycle state."""


class ReconciliationRequiredError(PaperError):
    """An uncertain external boundary requires explicit reconciliation."""
