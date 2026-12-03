"""Logging configuration for the QuantLab API."""

import logging


_HANDLER_MARKER = "_quantlab_handler"


def configure_logging() -> None:
    """Configure one development-safe console handler on the root logger.

    The marker prevents duplicate handlers when the application is reloaded or
    the setup function is called more than once during tests.
    """

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    if any(getattr(handler, _HANDLER_MARKER, False) for handler in root_logger.handlers):
        return

    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    setattr(handler, _HANDLER_MARKER, True)
    root_logger.addHandler(handler)
