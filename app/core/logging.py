from __future__ import annotations

import logging

_HANDLER_FLAG = "_veda_handler"
_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def configure_logging(level: str = "INFO") -> None:
    resolved_level = logging.getLevelNamesMapping().get(level.upper(), logging.INFO)
    root = logging.getLogger()

    if not any(getattr(handler, _HANDLER_FLAG, False) for handler in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(_LOG_FORMAT))
        setattr(handler, _HANDLER_FLAG, True)
        root.addHandler(handler)

    root.setLevel(resolved_level)
