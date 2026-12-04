"""Declarative base for QuantLab ORM models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class for all future SQLAlchemy ORM models."""
