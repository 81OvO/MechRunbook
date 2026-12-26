"""Offline technical and supply-chain checks with explicit scope and source pins."""
from .engine import review
from .evidence import review_pins
from .spec import EXTRA, KINDS, specification_sha256

__all__ = ["review", "review_pins", "specification_sha256", "tools"]


def tools():
    """Describe mandatory inputs for each supported family."""
    from ..review_cli import tools as describe

    return dict(describe("supply"), modes=["course", "engineering"],
                kinds={k: dict(interfaces=a.split(), duty=b.split(), ratings=dict(c),
                               optional_ratings=dict(EXTRA.get(k, {})))
                       for k, (a, b, c) in KINDS.items()},
                procurement_authorized=False)

