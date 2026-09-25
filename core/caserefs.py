"""
How a case is referred to, and how a list of them is ordered.

Two rules, small enough to look trivial and both load-bearing enough to have
caused a visible defect when they lived in a widget file.

They are separated from everything else because they are consumed from three
unrelated places (the subject's case-file facts, the Cases filter menu, and
the case tables) and a shared helper reachable only by importing a window is
not shared at all. That is how the sort key came to exist twice.
"""


def is_fir_number(value):
    """FIR numbers are written "NN/YY". Source file names never are.

    This is what separates a case row from an ingested-record row in
    `entity_info`, which mixes both. Without it the profile listed
    "financial_sample.csv" under FIRs and "Person / Phone" under Role in case:
    an actual defect, and one that read as the app not knowing the difference
    between a case and a spreadsheet.
    """
    parts = str(value).split("/")
    return len(parts) == 2 and all(p.strip().isdigit() for p in parts)


def fir_sort_key(fir):
    """Order FIRs by year, then by serial within the year.

    Plain string ordering puts 11/24 before 2/24, which reads as a sorting bug
    to anyone who works with these numbers. Anything that is not an FIR number
    sorts after everything that is, by its own text, so a mixed list is still
    deterministic rather than raising.
    """
    parts = str(fir).split("/")
    if len(parts) == 2 and all(p.strip().isdigit() for p in parts):
        number, year = parts
        return (0, int(year), int(number))
    return (1, str(fir))


def describe_case_filter(case_filter):
    """Say in words what the current case selection shows.

    The **tri-state is the load-bearing part**, and it is stated here so that
    every surface reads it the same way: `None` means every case, a populated
    set means those cases, and an empty set means *nothing at all*. Reading an
    empty selection as "no filter applied" is the obvious mistake, and it fails
    in the worst direction: the analyst deselects every case and is shown the
    entire network, which looks like the filter is broken rather than obeyed.
    """
    if case_filter is None:
        return "Showing all cases."
    if not case_filter:
        return "No cases selected — nothing to show. Pick at least one FIR."
    names = ", ".join(f"FIR {f}" for f in sorted(case_filter, key=fir_sort_key))
    return f"Showing {names}."


def case_filter_label(case_filter, total):
    """The Cases button's caption for the current selection.

    Every FIR ticked is shown as "All Cases" even when it arrived as an
    explicit set, because to the analyst that is what it is.
    """
    if case_filter is None:
        return "All Cases"
    if not case_filter:
        return "No cases selected"
    if len(case_filter) == 1:
        return f"FIR {next(iter(case_filter))}"
    if len(case_filter) == total:
        return "All Cases"
    return f"{len(case_filter)} of {total} cases"


def case_filter_status(case_filter, total):
    """The status bar's short form of the same selection.

    The status bar exists so the filter stays visible from every view; the
    graph tab's own controls vanish the moment the analyst looks elsewhere.
    """
    if case_filter is None:
        return f"all {total} cases"
    if not case_filter:
        return "no cases selected"
    if len(case_filter) == 1:
        return f"FIR {next(iter(case_filter))}"
    return f"{len(case_filter)} of {total} cases"
