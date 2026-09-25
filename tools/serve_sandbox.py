"""Serve the API over a disposable copy of the case file.

    python tools/serve_sandbox.py --port 8767
    python tools/serve_sandbox.py --port 8767 --variants   # a merge to review

Everything a browser can change goes somewhere that is thrown away: the case
file lives in memory, and photographs, scanned documents and the AI settings
file go to a scratch folder removed on exit. The real `data/` is only read.

Exists for the browser suite, and for trying the shell by hand without the
risk of an accepted merge or a test photo landing in the demo data.

`--no-env-keys` hides any AI key in the environment, so the "not configured"
paths can be exercised on a machine that has one.
"""
import argparse
import atexit
import copy
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--variants", action="store_true",
                        help="add a duplicate identity so the review queue is not empty")
    parser.add_argument("--no-env-keys", action="store_true",
                        help="ignore AI keys set in the environment")
    args = parser.parse_args()

    import uvicorn
    import ai_providers
    import persistence
    from fixtures import with_identity_variants
    from web.api import main as api
    from web.api.session import EngineSession

    data = copy.deepcopy(persistence.load_data())
    if args.variants:
        with_identity_variants(data)

    scratch = tempfile.mkdtemp(prefix="cna-sandbox-")
    atexit.register(shutil.rmtree, scratch, ignore_errors=True)
    if os.path.isdir(persistence.PHOTOS_DIR):
        shutil.copytree(persistence.PHOTOS_DIR, os.path.join(scratch, "photos"))
    if os.path.exists(persistence.PHOTOS_FILE):
        shutil.copy2(persistence.PHOTOS_FILE, os.path.join(scratch, "photos.json"))
    persistence.DATA_DIR = scratch
    persistence.PHOTOS_DIR = os.path.join(scratch, "photos")
    persistence.PHOTOS_FILE = os.path.join(scratch, "photos.json")
    persistence.SOURCES_DIR = os.path.join(scratch, "sources")
    ai_providers.SETTINGS_FILE = os.path.join(scratch, "ai_settings.json")
    if args.no_env_keys:
        ai_providers.env_key_for = lambda _provider: (None, None)
        ai_providers._state.update(key=None, key_source=None)

    api.SESSION = EngineSession(load=lambda: data, save=lambda _d: None)
    print(f"sandbox API on http://127.0.0.1:{args.port} (scratch {scratch})", flush=True)
    uvicorn.run(api.app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
