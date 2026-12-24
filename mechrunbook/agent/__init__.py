"""Design a solid cantilever from structured fields or controlled clauses."""
from .brief import compile_brief
from .engine import plan, solve

__all__ = ["compile_brief", "plan", "solve"]
