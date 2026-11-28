"""asyncio helpers.

psycopg's async driver cannot use Windows' default ProactorEventLoop, so on Windows we run on a
SelectorEventLoop. Production runs in Linux containers, where this changes nothing.
"""

import asyncio
import sys
from collections.abc import Callable, Coroutine
from typing import Any


def loop_factory() -> Callable[[], asyncio.AbstractEventLoop] | None:
    return asyncio.SelectorEventLoop if sys.platform == "win32" else None


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    """asyncio.run() that works with psycopg on every platform."""
    return asyncio.run(coro, loop_factory=loop_factory())
