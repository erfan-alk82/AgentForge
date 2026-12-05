"""Errors raised by agent tools."""

from __future__ import annotations


class WorkspaceError(Exception):
    """A tool-level failure reported back to the model, not a server error."""
