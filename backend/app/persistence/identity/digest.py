"""Domain-separated SHA-256 identities for new persistence payloads."""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from backend.app.persistence.errors import (
    IdentityVersionConflict,
    UnsupportedSerializationVersion,
)
from backend.app.persistence.serialization.canonical import (
    CANONICAL_SERIALIZER_VERSION,
    canonical_bytes,
)
from backend.app.persistence.validation.financial_fields import (
    DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION,
)

IDENTITY_CONTRACT_VERSION: Final = "persistence-identity-v1"
_DIGEST_DOMAIN_PREFIX: Final = b"quantlab.persistence.digest\x00"


def _require_component(value: str, label: str) -> str:
    """Validate a non-empty identity component without normalizing it."""

    if type(value) is not str or not value or value != value.strip():
        raise IdentityVersionConflict(f"{label} must be a non-empty trimmed string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise IdentityVersionConflict(f"{label} is not valid UTF-8") from exc
    return value


def _length_prefixed(value: bytes) -> bytes:
    """Encode one component without concatenation boundary ambiguity."""

    return struct.pack(">Q", len(value)) + value


@dataclass(frozen=True, slots=True)
class PersistenceDigest:
    """Immutable evidence for one versioned persistence digest."""

    serializer_version: str
    identity_version: str
    decimal_policy_version: str
    domain: str
    canonical_bytes: bytes
    digest: str

    @property
    def hex(self) -> str:
        """Return the lowercase SHA-256 digest."""

        return self.digest

    @property
    def digest_input(self) -> bytes:
        """Reconstruct the domain-separated hash input for audit tests."""

        return _build_digest_input(
            self.serializer_version,
            self.identity_version,
            self.domain,
            self.canonical_bytes,
        )


def _build_digest_input(
    serializer_version: str,
    identity_version: str,
    domain: str,
    payload: bytes,
) -> bytes:
    """Build unambiguous domain-separated digest bytes."""

    return b"".join(
        (
            _DIGEST_DOMAIN_PREFIX,
            _length_prefixed(serializer_version.encode("utf-8")),
            _length_prefixed(identity_version.encode("utf-8")),
            _length_prefixed(domain.encode("utf-8")),
            _length_prefixed(payload),
        )
    )


def compute_persistence_digest(
    fields: Mapping[str, object],
    *,
    domain: str,
    serializer_version: str = CANONICAL_SERIALIZER_VERSION,
    identity_version: str = IDENTITY_CONTRACT_VERSION,
    decimal_policy_version: str = DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION,
) -> PersistenceDigest:
    """Compute a versioned, domain-separated digest for typed persistence fields."""

    if serializer_version != CANONICAL_SERIALIZER_VERSION:
        raise UnsupportedSerializationVersion(
            f"unsupported serializer version: {serializer_version}"
        )
    if identity_version != IDENTITY_CONTRACT_VERSION:
        raise UnsupportedSerializationVersion(f"unsupported identity version: {identity_version}")
    if decimal_policy_version != DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION:
        raise UnsupportedSerializationVersion(
            f"unsupported Decimal identity policy version: {decimal_policy_version}"
        )
    serializer_version = _require_component(serializer_version, "serializer_version")
    identity_version = _require_component(identity_version, "identity_version")
    domain = _require_component(domain, "domain")
    payload = canonical_bytes(fields)
    digest_input = _build_digest_input(serializer_version, identity_version, domain, payload)
    digest = hashlib.sha256(digest_input).hexdigest()
    return PersistenceDigest(
        serializer_version=serializer_version,
        identity_version=identity_version,
        decimal_policy_version=decimal_policy_version,
        domain=domain,
        canonical_bytes=payload,
        digest=digest,
    )


__all__ = [
    "IDENTITY_CONTRACT_VERSION",
    "PersistenceDigest",
    "compute_persistence_digest",
]
