"""The default registry. Applications can provide their own mapping to run()."""

from .four_bar import FOUR_BAR
from .slider_crank import SLIDER_CRANK

DEFAULTS = {"slider_crank": SLIDER_CRANK, "four_bar": FOUR_BAR}
