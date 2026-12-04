"""Pluggable commission and adverse basis-point slippage contracts."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from quant_core.backtesting.contracts import OrderSide


@dataclass(frozen=True, slots=True)
class CostModelIdentity:
    """Stable, serializable identity for one commission or slippage model."""

    name: str
    version: str
    parameters: tuple[tuple[str, str], ...] = ()
    currency: str | None = None

    def __post_init__(self) -> None:
        """Validate deterministic model identity fields."""

        name = self.name.strip()
        version = self.version.strip()
        if not name:
            raise ValueError("cost model name must not be empty")
        if not version:
            raise ValueError("cost model version must not be empty")
        if self.currency is not None:
            currency = self.currency.strip().upper()
            if len(currency) != 3 or not currency.isalpha():
                raise ValueError("cost model currency must be a three-letter code")
            object.__setattr__(self, "currency", currency)
        normalized = tuple((key.strip(), value) for key, value in self.parameters)
        if any(not key for key, _ in normalized):
            raise ValueError("cost model parameter names must not be empty")
        if any(not isinstance(value, str) for _, value in normalized):
            raise TypeError("cost model parameter values must be strings")
        if len({key for key, _ in normalized}) != len(normalized):
            raise ValueError("cost model parameter names must be unique")
        if normalized != tuple(sorted(normalized)):
            raise ValueError("cost model parameters must be sorted by name")
        if any(value.strip().lower() in _NON_FINITE_TEXT for _, value in normalized):
            raise ValueError("cost model parameters must not contain non-finite values")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "parameters", normalized)

    @property
    def canonical_mapping(self) -> dict[str, object]:
        """Return a JSON-ready identity mapping for the run fingerprint."""

        result: dict[str, object] = {
            "name": self.name,
            "parameters": dict(self.parameters),
            "version": self.version,
        }
        if self.currency is not None:
            result["currency"] = self.currency
        return result


class CommissionModel(Protocol):
    """Protocol for configurable commission calculations."""

    @property
    def identity(self) -> CostModelIdentity:
        """Return the complete model identity and parameters."""

    def calculate(
        self,
        *,
        side: OrderSide,
        quantity: Decimal,
        execution_price: Decimal,
    ) -> Decimal:
        """Return commission in the identity currency."""


class SlippageModel(Protocol):
    """Protocol for configurable adverse execution-price adjustments."""

    @property
    def identity(self) -> CostModelIdentity:
        """Return the complete model identity and parameters."""

    def apply(self, *, side: OrderSide, reference_price: Decimal) -> Decimal:
        """Return an adverse execution price from a reference price."""


@dataclass(frozen=True, slots=True)
class PerShareCommission:
    """Reference commission model with an explicit rate and minimum."""

    per_share: Decimal
    minimum: Decimal
    currency: str
    model_version: str = "1.0.0"

    def __post_init__(self) -> None:
        """Require finite non-negative commission configuration."""

        _validate_non_negative(self.per_share, "per_share")
        _validate_non_negative(self.minimum, "minimum")
        currency = self.currency.strip().upper()
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError("commission currency must be a three-letter code")
        if not self.model_version.strip():
            raise ValueError("commission model version must not be empty")
        object.__setattr__(self, "currency", currency)

    @property
    def identity(self) -> CostModelIdentity:
        """Return the versioned commission model identity."""

        return CostModelIdentity(
            name="per_share_commission",
            version=self.model_version,
            parameters=(
                ("minimum", _decimal_text(self.minimum)),
                ("per_share", _decimal_text(self.per_share)),
            ),
            currency=self.currency,
        )

    def calculate(
        self,
        *,
        side: OrderSide,
        quantity: Decimal,
        execution_price: Decimal,
    ) -> Decimal:
        """Calculate the minimum-adjusted per-share commission."""

        del side
        _validate_positive(quantity, "quantity")
        _validate_positive(execution_price, "execution_price")
        return max(quantity * self.per_share, self.minimum)


@dataclass(frozen=True, slots=True)
class BasisPointSlippage:
    """Reference slippage model with adverse Decimal basis-point arithmetic."""

    basis_points: Decimal
    model_version: str = "1.0.0"

    def __post_init__(self) -> None:
        """Require finite bps below the point at which a sell becomes invalid."""

        if not isinstance(self.basis_points, Decimal):
            raise TypeError("basis_points must use Decimal")
        if not self.basis_points.is_finite():
            raise ValueError("basis_points must be finite")
        if self.basis_points < Decimal("0"):
            raise ValueError("basis_points must not be negative")
        if self.basis_points >= Decimal("10000"):
            raise ValueError("basis_points must be less than 10000")
        if not self.model_version.strip():
            raise ValueError("slippage model version must not be empty")

    @property
    def identity(self) -> CostModelIdentity:
        """Return the versioned slippage model identity."""

        return CostModelIdentity(
            name="basis_point_slippage",
            version=self.model_version,
            parameters=(("basis_points", _decimal_text(self.basis_points)),),
        )

    def apply(self, *, side: OrderSide, reference_price: Decimal) -> Decimal:
        """Apply adverse buy-up or sell-down slippage to a reference price."""

        _validate_positive(reference_price, "reference_price")
        rate = self.basis_points / Decimal("10000")
        if side is OrderSide.BUY:
            return reference_price * (Decimal("1") + rate)
        if side is OrderSide.SELL:
            return reference_price * (Decimal("1") - rate)
        raise ValueError("unsupported order side")


def _decimal_text(value: Decimal) -> str:
    """Serialize a finite Decimal without binary floating-point conversion."""

    return format(value, "f")


def _validate_non_negative(value: Decimal, field_name: str) -> None:
    """Require a finite Decimal that is zero or positive."""

    if not isinstance(value, Decimal):
        raise TypeError(f"{field_name} must use Decimal")
    if not value.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if value < Decimal("0"):
        raise ValueError(f"{field_name} must not be negative")


def _validate_positive(value: Decimal, field_name: str) -> None:
    """Require a finite positive Decimal input."""

    if not isinstance(value, Decimal):
        raise TypeError(f"{field_name} must use Decimal")
    if not value.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if value <= Decimal("0"):
        raise ValueError(f"{field_name} must be positive")


_NON_FINITE_TEXT = frozenset(
    {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}
)
