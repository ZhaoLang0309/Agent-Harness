import asyncio
from collections.abc import Callable, Coroutine
from threading import Event
from typing import Any

class OperationCancelled(Exception):
    """The caller's cooperative cancellation signal was observed."""

async def _wait_for_cancellation(cancel_event: Event) -> None:
    while not cancel_event.is_set():
        await asyncio.sleep(0.05)

async def _join_owned(
        tasks: tuple[asyncio.Task[Any], ...],
        *,
        cancel: bool
) -> None:
    if cancel:
        for task in tasks:
            if not task.done():
                task.cancel()

    async def settle() -> None:
        await asyncio.gather(*tasks, return_exceptions=True)

    cleanup = asyncio.create_task(settle())
    interrupted = False
    while not cleanup.done():
        try:
            await asyncio.shield(cleanup)
        except asyncio.CancelledError:
            interrupted = True

    cleanup.result()
    if interrupted:
        raise asyncio.CancelledError

async def await_cancellable[T](
        operation: Callable[[], Coroutine[Any, Any, T]],
        *,
        cancel_event: Event
) -> T:
    if cancel_event.is_set():
        raise OperationCancelled

    work = asyncio.create_task(operation())
    watcher = asyncio.create_task(_wait_for_cancellation(cancel_event))
    try:
        await asyncio.wait(
            (work, watcher),
            return_when=asyncio.FIRST_COMPLETED
        )
        if work.done():
            return work.result()
        raise OperationCancelled
    finally:
        await _join_owned((work, watcher), cancel=True)

async def run_sync_owned[T](
        operation: Callable[[], T],
        *,
        cancel_event: Event
) -> T:
    if cancel_event.is_set():
        raise OperationCancelled

    work = asyncio.create_task(asyncio.to_thread(operation))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        cancel_event.set()
        await _join_owned((work,), cancel=False)
        raise


async def await_cleanup[T](operation: Callable[[], Coroutine[Any, Any, T]]) -> T:
    """Finish owned async cleanup even if its caller is cancelled meanwhile."""
    work = asyncio.create_task(operation())
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        await _join_owned((work,), cancel=False)
        raise
