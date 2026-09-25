"""Serve the API over N copies of the demo data, for load checks.

    python tools/serve_scaled.py 25 --port 8766

The copies get disjoint names (see `engine_snapshot.scaled_inputs`), so the
identity resolver keeps them apart and the graph genuinely grows: 25x is 209
entities and 4,713 links. Nothing is written: the session's save is a no-op,
and the real `data/cases.json` is only ever read.

Renderer and engine timings on ten cards say nothing about scale. The engine
was 3.6x too slow at this scale until Phase 0; the renderer gets the same
treatment.
"""
import argparse
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("factor", type=int)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    import uvicorn
    import persistence
    from engine_snapshot import scaled_inputs
    from web.api import main as api
    from web.api.session import EngineSession

    base = persistence.load_data()
    cases, records = scaled_inputs(base, args.factor)
    data = copy.deepcopy(base)
    data["cases"] = cases
    data["ingested_records"] = records

    api.SESSION = EngineSession(load=lambda: data, save=lambda _d: None)
    uvicorn.run(api.app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
