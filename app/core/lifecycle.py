"""Graceful shutdown handler on SIGTERM/SIGINT for issue #31."""

import logging
import signal

logger = logging.getLogger(__name__)

_is_shutting_down = False


def is_shutting_down() -> bool:
    return _is_shutting_down


def install_signal_handlers(grace_seconds: int = 30) -> None:
    """Register SIGTERM/SIGINT handlers for graceful shutdown."""
    previous = {}

    def _handler(signum, frame):
        global _is_shutting_down
        _is_shutting_down = True
        logger.info("Received signal %d, initiating graceful shutdown.", signum)
        # Hand over to the server's own handler, otherwise the process never stops.
        prior = previous.get(signum)
        if callable(prior):
            prior(signum, frame)
        elif prior == signal.SIG_DFL:
            signal.signal(signum, signal.SIG_DFL)
            signal.raise_signal(signum)

    for sig in (signal.SIGTERM, signal.SIGINT):
        previous[sig] = signal.signal(sig, _handler)

    logger.info("Graceful shutdown handlers installed (grace=%ds).", grace_seconds)
