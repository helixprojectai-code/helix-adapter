"""Re-export of the usage meter.

The implementation lives in ``helix_adapter.meter``: the public trial page is served by
``widget/api.py``, which imports the installed package rather than this service directory, and the
trial's cap and the service's quota must read the same counter. This module stays so service code
written against ``foundry.metering`` keeps working, and so there is one obvious place to look when
reading the service.

Nothing here should grow logic; put it in ``helix_adapter/meter.py``.
"""

from helix_adapter.meter import (  # noqa: F401
    DEFAULT_DB,
    allowance,
    check,
    db_path,
    period_key,
    read,
    record,
    reset,
)

__all__ = [
    "DEFAULT_DB",
    "allowance",
    "check",
    "db_path",
    "period_key",
    "read",
    "record",
    "reset",
]
