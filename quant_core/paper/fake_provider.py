"""Deterministic in-memory MarketDataProvider for P5-02 tests."""

from collections.abc import AsyncIterator, Iterable, Sequence

from quant_core.data.contracts import Instrument
from quant_core.paper.errors import InvalidStateError
from quant_core.paper.market_events import MarketEvent
from quant_core.paper.protocols import MarketDataProvider
from quant_core.paper.types import ConnectionState


class FakeMarketDataProvider(MarketDataProvider):
    """Manual-advance provider with no network, SDK, sleep, or real clock."""

    def __init__(self, events: Iterable[MarketEvent]) -> None:
        """Store the caller's fixed event sequence without sorting or repairing."""

        self._events = tuple(events)
        self._cursor = 0
        self._subscriptions: set[Instrument] = set()
        self._state = ConnectionState.DISCONNECTED

    @property
    def connection_state(self) -> ConnectionState:
        """Return the current deterministic connection state."""

        return self._state

    @property
    def cursor(self) -> int:
        """Return the number of input events already inspected."""

        return self._cursor

    @property
    def subscriptions(self) -> frozenset[Instrument]:
        """Return the immutable current subscription set."""

        return frozenset(self._subscriptions)

    async def connect(self) -> None:
        """Move to connected state without external side effects."""

        self._state = ConnectionState.CONNECTED

    async def disconnect(self) -> None:
        """Move to disconnected state and preserve the event cursor."""

        self._state = ConnectionState.DISCONNECTED

    async def subscribe(self, instruments: Sequence[Instrument]) -> None:
        """Add subscriptions idempotently while connected."""

        self._require_connected()
        self._subscriptions.update(instruments)

    async def unsubscribe(self, instruments: Sequence[Instrument]) -> None:
        """Remove subscriptions idempotently while connected."""

        self._require_connected()
        for instrument in instruments:
            self._subscriptions.discard(instrument)

    def advance(self) -> MarketEvent | None:
        """Return the next subscribed event, preserving fixed input order."""

        self._require_connected()
        while self._cursor < len(self._events):
            event = self._events[self._cursor]
            self._cursor += 1
            if event.instrument in self._subscriptions:
                return event
        return None

    def event_stream(self) -> AsyncIterator[MarketEvent]:
        """Expose manual input as an async stream without waiting."""

        async def stream() -> AsyncIterator[MarketEvent]:
            while self._state is ConnectionState.CONNECTED:
                event = self.advance()
                if event is None:
                    return
                yield event

        return stream()

    def _require_connected(self) -> None:
        if self._state is not ConnectionState.CONNECTED:
            raise InvalidStateError("fake provider is not connected")
