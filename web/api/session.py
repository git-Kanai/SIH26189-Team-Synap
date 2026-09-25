"""
One engine, many requests.

The desktop app has a single `IntelligenceEngine` owned by a single window, and
the projection settings (`min_confidence`, `case_filter`, `show_hypotheses`,
`key_player_count`) are plain mutable attributes on it. That is exactly right
for one window driven by one person. It is exactly wrong for HTTP, where two
requests asking for different projections would otherwise overwrite each
other's settings mid-rebuild and hand each caller the other's graph.

Rather than change the engine (Phase 1's whole claim is that the engine is
*unchanged*), this module owns the concurrency:

**One lock, one realised projection, and no engine object escapes it.** A
request declares the projection it wants, and everything it reads happens
inside the lock while that projection is the one the engine holds. Nothing
hands an engine reference back to a route to use later, because the settings
under it would move.

**The cache is deliberately of size one.** A rebuild at demo scale is about
5 ms, so caching for speed is not the point, but the frontend fetches the
graph, the roles, the disruption set and the movement tables *at the same
settings*, one after another, and realising the same projection four times is
silly. A size-one "is this already what the engine holds" check collapses
exactly that burst and nothing else. Anything larger would mean keeping several
derived states alive and is a Phase 2 decision, once there is a measurement
that asks for it.

**`data_version` is the invalidation key.** It increments on every mutation,
and it is part of the projection key, so a merge decision or a new case
invalidates every cached projection by construction rather than by anyone
remembering to clear something.
"""

import threading
from contextlib import contextmanager

import persistence
from core.engine import IntelligenceEngine, empty_decisions


class EngineSession:
    """The server's single derived view of the case file.

    Not a per-user session: one process, one case file, one engine, exactly
    like the desktop app. Multi-tenancy is a Phase 2 question and pretending to
    answer it here would mean designing against a schema that does not exist.
    """

    def __init__(self, load=None, save=None):
        # Injectable so the conformance test and any future storage backend can
        # drive this without touching data/cases.json.
        self._load = load or persistence.load_data
        self._save = save or persistence.save_data

        self._lock = threading.RLock()
        self._engine = IntelligenceEngine()
        self._data = None
        self._realised = None       # the projection key the engine currently holds
        self.data_version = 0
        self.reload()

    # -- raw data ------------------------------------------------------------

    @property
    def data(self):
        """The raw source dict. Read-only by convention: mutate through
        `mutate()` so the save and the re-derivation cannot be forgotten."""
        return self._data

    def reload(self):
        """Read the case file from disk and re-derive everything."""
        with self._lock:
            self._data = self._load()
            self._rederive()

    def _rederive(self):
        """Full re-derivation from the raw sources: the expensive path, needed
        whenever the underlying data changes rather than merely what is shown."""
        data = self._data
        self._engine.rebuild(
            cases=data.get("cases", []),
            unlinked_people=data.get("unlinked_people", []),
            manual_links=data.get("manual_links", []),
            ingested_records=data.get("ingested_records", []),
            person_details_extra=data.get("person_details_extra", {}),
            decisions=data.get("decisions") or empty_decisions(),
        )
        self.data_version += 1
        # rebuild() left its own projection realised; record what it was so the
        # next request at those settings does not rebuild the graph again.
        self._realised = self._key_for(
            self._engine.min_confidence,
            self._engine.case_filter,
            self._engine.show_hypotheses,
            self._engine.key_player_count,
        )

    @contextmanager
    def mutate(self):
        """Change the raw sources, then persist and re-derive.

        Yields the raw data dict. On a clean exit the file is written and
        everything is re-derived; on an exception nothing is written, which
        matters because a half-applied import would otherwise be saved.

        Only raw sources and analyst decisions are ever in this dict. Derived
        state must never be written back. That invariant is the reason the
        whole model is adoptable, and it does not stop being true over HTTP.
        """
        with self._lock:
            yield self._data
            self._save(self._data)
            self._rederive()

    # -- projections ---------------------------------------------------------

    @staticmethod
    def _key_for(min_confidence, case_filter, hypotheses, k):
        cases = None if case_filter is None else frozenset(case_filter)
        return (round(float(min_confidence), 6), cases, bool(hypotheses), int(k))

    @contextmanager
    def projection(self, min_confidence=0.0, cases=None, hypotheses=False, k=3):
        """Hold the engine at one projection for the duration of the block.

        `cases` is the case filter and its tri-state is load-bearing: None is
        every case, a collection is those cases, and an empty collection is
        nothing at all (see `core.caserefs.describe_case_filter`). It survives
        the trip through a query string intact. See `parse_cases` in main.py,
        which is where the HTTP-shaped version of that distinction is made.

        Read everything you need inside the block. The engine object is not
        safe to keep: the next request will move the settings under it.
        """
        with self._lock:
            key = self._key_for(min_confidence, cases, hypotheses, k)
            if key != self._realised:
                engine = self._engine
                engine.min_confidence = float(min_confidence)
                engine.case_filter = None if cases is None else set(cases)
                engine.show_hypotheses = bool(hypotheses)
                engine.key_player_count = int(k)
                engine.rebuild_graph()
                self._realised = key
            yield self._engine

    @contextmanager
    def engine(self):
        """The engine at whatever projection it happens to hold.

        For the things that do not depend on the projection at all: merge
        candidates, the raw ledger, the entity store, the AI context. Taking
        the lock is still required; reading a store mid-rebuild is a race like
        any other.
        """
        with self._lock:
            yield self._engine
