"""SQLAlchemy 2 typed mappings for the approved P5 persistence scope.

Importing this package only registers table metadata. It does not create an
engine, open a connection, execute DDL, or write to PostgreSQL.
"""

from backend.app.db.models.account import PaperAccount, PaperCommandRecord
from backend.app.db.models.attempts import PaperCommandAttemptEvent
from backend.app.db.models.financial import (
    PaperAccountSnapshot,
    PaperFill,
    PaperLedgerEntry,
    PaperPosition,
    PaperStrategyPosition,
)
from backend.app.db.models.market import MarketDataEvent
from backend.app.db.models.migration_plan import (
    DEFERRED_FOREIGN_KEYS,
    MIGRATION_INDEXES,
    MIGRATION_TABLES,
    revision_for_table,
)
from backend.app.db.models.orders import PaperOrder, PaperOrderStatusHistory
from backend.app.db.models.recovery import RecoveryCheckpoint, StrategyRuntimeCheckpoint
from backend.app.db.models.reference import Instrument, Strategy, StrategyRun, TradingSession
from backend.app.db.models.reservations import PaperCashReservation, PaperPositionReservation
from backend.app.db.models.risk import RiskDecision, RiskEvent, SystemEvent

__all__ = [
    "Instrument",
    "DEFERRED_FOREIGN_KEYS",
    "MIGRATION_INDEXES",
    "MIGRATION_TABLES",
    "MarketDataEvent",
    "PaperAccount",
    "PaperAccountSnapshot",
    "PaperCashReservation",
    "PaperCommandAttemptEvent",
    "PaperCommandRecord",
    "PaperFill",
    "PaperLedgerEntry",
    "PaperOrder",
    "PaperOrderStatusHistory",
    "PaperPosition",
    "PaperPositionReservation",
    "PaperStrategyPosition",
    "RecoveryCheckpoint",
    "RiskDecision",
    "RiskEvent",
    "Strategy",
    "StrategyRun",
    "StrategyRuntimeCheckpoint",
    "SystemEvent",
    "TradingSession",
    "revision_for_table",
]
