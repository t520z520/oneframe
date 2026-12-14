"""Observation adapter for an application chosen by the session owner."""
from contextlib import contextmanager

from oneframe import Display


@contextmanager
def open_session(*client: str):
    """Yield a capture callable for one private display."""
    if not client:
        raise ValueError("Missing client command")
    with Display() as display:
        display.launch(*client)
        display.wait_mapped()
        yield display.observe
