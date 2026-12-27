"""Offline two-stage parallel-shaft helical reducer synthesis and checks."""
from .bundle import build, verify
from .model import layout

__all__ = ["layout", "build", "verify"]
