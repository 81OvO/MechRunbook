"""Offline design and evidence entry points for a limited native revolute pair."""
from .. import __version__
from ..api import digest
from ..sweep import count, fields, require, seq
from .design import plan
from .evidence import Fault, motion

__all__ = ["plan","review"]


def review(data, *, package=None):
    """Plan from dimensions, check synthetic motion or inspect signed local input copies."""
    require(type(data) is dict, "expected rotary request")
    if "synthetic" in data:
        fields(data,"schema design synthetic")
        count(data["schema"],1,1)
        require(package is None,"synthetic trials cannot be a native package")
        result=plan(data["design"])
        result.update(mode="synthetic",native_status="NOT_RUN",host_status="NOT_RUN")
        try:
            trials=motion(data["design"],seq(data["synthetic"],1,8),["synthetic"])
            result.update(status="PASS",reason="synthetic_motion_only",motion_status="PASS",trials=trials)
        except Fault as exc:
            result.update(status="FAIL",reason=str(exc),motion_status="FAIL")
    else:
        result=plan(data)
        if package is not None:
            from .capture import inspect
            result.update(inspect(data,result,package))
    return dict(result,version=__version__,input_sha256=digest(data))

