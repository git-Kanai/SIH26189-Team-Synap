"""
OSINT account enumeration: which platforms an email address is registered on.

Wraps `holehe`, which checks ~120 sites by asking each one's password-reset or
signup endpoint whether the address is already in use. Nothing here logs in
anywhere, and nothing is queried but the sites themselves: there is no
intermediary service and no API key.

holehe is driven through its module functions rather than its command line. The
CLI prints for a human: tqdm progress bars, ANSI escape codes including a
mid-run clear-screen, and a donation banner on every invocation. Scraping that
back into structured rows would be fragile. The module functions return plain
dicts, so this module calls those and does its own presentation.

Results stream rather than arriving in a batch. A scan is ~120 independent HTTP
requests run concurrently and they finish out of order over several seconds, so
`scan()` takes a callback and invokes it per site as that site answers, which
lets a caller show progress instead of waiting for the whole batch. The run
takes a few seconds in total, fast enough that a UI can pace its display of
the rows rather than render each one as it lands.

holehe is built on trio, not asyncio, hence `trio.run` below.
"""

from types import SimpleNamespace

# Both are holehe's own dependencies; importing them here fails loudly and
# early rather than midway through a scan.
import httpx
import trio

from holehe.core import get_functions, import_submodules, launch_module

DEFAULT_TIMEOUT = 10

# holehe checks a handful of adult sites. They are excluded by default because
# this tool gets demonstrated on a projector, not because the result would be
# worthless to an investigation: for some case types it is the opposite.
# `include_adult=True` puts them back for an enquiry that needs them.
ADULT_MODULES = frozenset({
    "pornhub", "redtube", "xnxx", "xvideos", "babeshows",
})

# Ordering matters only for display; holehe returns whatever finishes first.
RESULT_FIELDS = ("name", "domain", "exists", "rateLimit",
                 "emailrecovery", "phoneNumber", "others")


def normalise(result):
    """One holehe module's dict, reduced to the fields this app shows.

    Modules are contributed per-site and are not uniform about which optional
    keys they set, so every field is read defensively. `exists` is the only key
    always present.
    """
    return {
        "name": result.get("name") or result.get("domain") or "unknown",
        "domain": result.get("domain") or "",
        "exists": bool(result.get("exists")),
        "rate_limited": bool(result.get("rateLimit")),
        # A masked recovery email or phone number is a lead in itself, so
        # these partial details are carried through rather than dropped.
        "recovery_email": result.get("emailrecovery") or "",
        "recovery_phone": result.get("phoneNumber") or "",
        "extra": result.get("others") or "",
    }


def _module_name(fn):
    return getattr(fn, "__name__", "?")


def _filtered(websites, include_adult):
    if include_adult:
        return list(websites)
    return [fn for fn in websites if _module_name(fn) not in ADULT_MODULES]


def site_names(include_adult=False):
    """Every site the scan will check, for a caller that wants to show the
    list before any of them answer."""
    modules = import_submodules("holehe.modules")
    args = SimpleNamespace(nopasswordrecovery=False)
    return [_module_name(fn)
            for fn in _filtered(get_functions(modules, args), include_adult)]


def scan(email, on_result=None, on_start=None, timeout=DEFAULT_TIMEOUT,
         password_recovery=True, include_adult=False):
    """Checks `email` against every site holehe knows and returns the list of
    normalised results.

    `on_result(dict)` is called once per site as that site answers, from
    inside the scan's own thread, so a GUI caller must marshal onto its UI
    thread (a Qt signal does this).
    `on_start(list_of_site_names)` is called once, before any request goes out.

    Raises whatever holehe raises, for the caller to surface: a scan that
    silently returned nothing would look identical to an address with no
    accounts.
    """
    args = SimpleNamespace(nopasswordrecovery=not password_recovery)
    modules = import_submodules("holehe.modules")
    websites = _filtered(get_functions(modules, args), include_adult)

    if on_start is not None:
        on_start([_module_name(fn) for fn in websites])

    collected = []

    async def _run():
        client = httpx.AsyncClient(timeout=timeout)

        async def one(website):
            # Each task gets its own sink. Sharing `collected` and slicing it
            # by length would race: tasks append concurrently, so a slice can
            # pick up another site's result and attribute it to this one.
            mine = []
            try:
                await launch_module(website, email, client, mine)
            except Exception:
                # One site being unreachable is not a failed scan. holehe's
                # own runner does the same.
                return
            for raw in mine:
                row = normalise(raw)
                collected.append(row)
                if on_result is not None:
                    on_result(row)

        async with trio.open_nursery() as nursery:
            for website in websites:
                nursery.start_soon(one, website)

        await client.aclose()

    trio.run(_run)
    return sorted(collected, key=lambda r: r["name"])


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        print("Usage: python osint.py <email>")
        raise SystemExit(1)

    def show(row):
        if row["exists"]:
            print(f"[+] {row['name']}")

    found = [r for r in scan(sys.argv[1], on_result=show) if r["exists"]]
    print(f"\n{len(found)} account(s) found.")
