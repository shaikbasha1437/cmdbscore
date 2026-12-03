"""Exceptions raised for bad input or configuration."""

from __future__ import annotations


class CmdbScoreError(Exception):
    """Base class for errors that should be shown to the user without a traceback."""


class ConfigError(CmdbScoreError):
    """The configuration file is unreadable or has invalid values."""


class LoadError(CmdbScoreError):
    """An export file could not be read."""
