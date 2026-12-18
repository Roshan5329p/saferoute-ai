"""Database transaction helper with replica-set ACID support and compensating fallback.

On MongoDB Atlas / replica sets, multi-collection workflows run inside a Motor transaction.
When running on standalone MongoDB or mongomock-motor (which do not support sessions),
explicit compensating rollbacks undo earlier writes if a subsequent step fails.
"""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, List, Tuple

from backend.app.db.mongo import is_mock_database

logger = logging.getLogger("saferoute.transactions")


async def run_atomic_workflow(
    db: Any,
    steps: List[Tuple[Callable[[Any], Awaitable[Any]], Callable[[], Awaitable[Any]]]],
) -> List[Any]:
    """Execute ordered `(action_fn(session_or_none), compensate_fn())` steps atomically."""
    client = getattr(db, "client", None)
    use_session = (not is_mock_database(db)) and client is not None and hasattr(client, "start_session")

    if use_session and client is not None:
        try:
            async with await client.start_session() as session:
                async with session.start_transaction():
                    results: List[Any] = []
                    for action_fn, _comp_fn in steps:
                        results.append(await action_fn(session))
                    return results
        except Exception as exc:
            # If the server is standalone (Transaction numbers only allowed on replica set) fall through to compensation;
            # otherwise transaction already aborted cleanly — re-raise application/DB error!
            msg = str(exc).lower()
            if "replica set" not in msg and "mongos" not in msg and "not supported" not in msg:
                raise

    # Compensating fallback (for mongomock or standalone single-node MongoDB)
    completed_comps: List[Callable[[], Awaitable[Any]]] = []
    results = []
    try:
        for action_fn, comp_fn in steps:
            res = await action_fn(None)
            completed_comps.append(comp_fn)
            results.append(res)
        return results
    except Exception:
        for comp_fn in reversed(completed_comps):
            try:
                await comp_fn()
            except Exception:
                logger.exception("Compensating rollback step failed")
        raise
