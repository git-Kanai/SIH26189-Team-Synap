"""
Evidence ledger. Every link in the graph is a claim carrying a source, a
method and a confidence, never a bare fact.

Each link is an Assertion recording where it came from and how it was
obtained, so an edge read from a clean CSV row and an edge extracted by an
LLM from a blurry scan are distinguishable. The AI layer cites those
sources.

Confidence combination
----------------------
Repeated rows in one CSV are not independent evidence: a thousand calls in
one file is still one source saying one thing. Confidence is the MAX within
a source, then combined ACROSS distinct sources with a noisy-OR
(1 - prod(1 - c)), so two mediocre independent sources outweigh one good one.
"""

from dataclasses import dataclass, field

# How a claim was obtained -> how much it is worth on its own.
METHOD_CONFIDENCE = {
    "analyst": 1.00,          # a human investigator asserted it directly
    "csv_row": 0.95,          # structured record, machine-read
    "structured_field": 0.90, # typed into the case form by an operator
    "ai_extraction": 0.70,    # LLM read a document (FIR scan/PDF)
    "ai_text_extraction": 0.60,  # LLM read free text; looser, more inference
    "tower_colocation": 0.55, # shared tower: same area, not provably together
    "inference": 0.35,        # derived here; a lead, never a fact
}

METHOD_LABEL = {
    "analyst": "Analyst-asserted",
    "csv_row": "Structured record",
    "structured_field": "Case file field",
    "ai_extraction": "AI-extracted (document)",
    "ai_text_extraction": "AI-extracted (free text)",
    "tower_colocation": "Tower co-location (inferred proximity)",
    "inference": "Inferred hypothesis",
}

TIER_CORROBORATED = "corroborated"
TIER_SINGLE = "single_source"
TIER_HYPOTHESIS = "hypothesis"


@dataclass
class Assertion:
    subject: str
    predicate: str
    object: str
    source_type: str
    source_ref: str
    method: str
    confidence: float = None
    timestamp: str = None
    locator: str = ""
    attributes: dict = field(default_factory=dict)
    verification: str = "unverified"

    def __post_init__(self):
        if self.confidence is None:
            self.confidence = METHOD_CONFIDENCE.get(self.method, 0.5)

    @property
    def source_key(self):
        """Identifies the independent source this claim came from. Two rows of
        the same CSV share a key; an FIR and a CDR file do not."""
        return f"{self.source_type}:{self.source_ref}"

    @property
    def method_label(self):
        return METHOD_LABEL.get(self.method, self.method)

    @property
    def is_hypothesis(self):
        return self.method == "inference"

    def effective_confidence(self):
        if self.verification == "confirmed":
            return 1.0
        if self.verification == "rejected":
            return 0.0
        return self.confidence

    def to_dict(self):
        return {
            "subject": self.subject, "predicate": self.predicate, "object": self.object,
            "source_type": self.source_type, "source_ref": self.source_ref,
            "method": self.method, "confidence": self.confidence,
            "timestamp": self.timestamp, "locator": self.locator,
            "attributes": self.attributes, "verification": self.verification,
        }

    @staticmethod
    def from_dict(d):
        return Assertion(**d)


def pair_key(a, b):
    return tuple(sorted((a, b)))


def combine_confidence(assertions):
    """Noisy-OR across distinct sources, max within a source. See module docstring."""
    best_per_source = {}
    for assertion in assertions:
        conf = assertion.effective_confidence()
        key = assertion.source_key
        if conf > best_per_source.get(key, 0.0):
            best_per_source[key] = conf
    combined = 0.0
    for conf in best_per_source.values():
        combined = combined + conf - (combined * conf)
    return round(combined, 4)


class AssertionLedger:
    """All claims, indexed by the canonical entity pair they concern."""

    def __init__(self, resolve=None):
        # resolve maps a raw source name to its canonical display name; identity
        # by default so the ledger is usable before resolution exists.
        self._resolve = resolve or (lambda name: name)
        self._assertions = []
        self._by_pair = {}

    def set_resolver(self, resolve):
        self._resolve = resolve
        self.reindex()

    def resolve(self, name):
        return self._resolve(name)

    def add(self, assertion):
        self._assertions.append(assertion)
        self._index(assertion)
        return assertion

    def _index(self, assertion):
        subject = self._resolve(assertion.subject)
        obj = self._resolve(assertion.object)
        if not subject or not obj or subject == obj:
            return
        self._by_pair.setdefault(pair_key(subject, obj), []).append(assertion)

    def reindex(self):
        self._by_pair = {}
        for assertion in self._assertions:
            self._index(assertion)

    def all(self):
        return list(self._assertions)

    def pairs(self):
        return list(self._by_pair.keys())

    def for_pair(self, a, b):
        return list(self._by_pair.get(pair_key(self._resolve(a), self._resolve(b)), []))

    def for_entity(self, name):
        canonical = self._resolve(name)
        out = []
        for (u, v), assertions in self._by_pair.items():
            if u == canonical or v == canonical:
                out.extend(assertions)
        return out

    def sources_for_pair(self, a, b):
        return sorted({x.source_key for x in self.for_pair(a, b)})

    def confidence_for_pair(self, a, b):
        return combine_confidence(self.for_pair(a, b))

    def tier_for_pair(self, a, b):
        assertions = self.for_pair(a, b)
        if not assertions:
            return TIER_HYPOTHESIS
        solid = [x for x in assertions if not x.is_hypothesis and x.verification != "rejected"]
        if not solid:
            return TIER_HYPOTHESIS
        if len({x.source_key for x in solid}) >= 2:
            return TIER_CORROBORATED
        return TIER_SINGLE

    def summary_for_pair(self, a, b):
        """Everything the evidence panel needs to explain one link."""
        assertions = self.for_pair(a, b)
        return {
            "pair": (self._resolve(a), self._resolve(b)),
            "confidence": combine_confidence(assertions),
            "tier": self.tier_for_pair(a, b),
            "sources": sorted({x.source_key for x in assertions}),
            "assertions": sorted(assertions, key=lambda x: -x.effective_confidence()),
        }

    def verify_pair(self, a, b, verification):
        for assertion in self.for_pair(a, b):
            assertion.verification = verification

    def verification_state(self, a, b):
        assertions = [x for x in self.for_pair(a, b) if not x.is_hypothesis]
        if not assertions:
            return "unverified"
        states = {x.verification for x in assertions}
        if states == {"confirmed"}:
            return "confirmed"
        if states == {"rejected"}:
            return "rejected"
        return "unverified"


def project_to_graph(ledger, min_confidence=0.0, include_hypotheses=False,
                     isolated_names=None, entity_types=None,
                     case_filter=None, case_index=None, nx=None):
    """Builds the networkx graph the UI renders from the ledger.

    Nodes are keyed by canonical display name rather than entity ID, so the
    profile/photo/tab code keeps working unchanged and a merge appears as two
    nodes collapsing into one.

    case_filter: None shows everyone (the default). A set of FIR numbers
    restricts the graph to entities named in at least one of those FIRs (per
    case_index), but keeps every evidenced link BETWEEN those entities from
    any source, not only the ones the FIR itself created. A CDR call between
    two co-accused still shows; a call from one of them to someone outside
    the selected FIRs does not, since that person was never named in the
    case. An empty set (every FIR deselected) shows nothing. Standalone
    people belonging to no FIR are shown only when unfiltered, since no FIR
    selection can include them.
    """
    if nx is None:
        import networkx as nx  # deferred so this module stays importable without it

    graph = nx.Graph()
    entity_types = entity_types or {}
    case_index = case_index or {}

    filtering = case_filter is not None
    included = None
    if filtering:
        wanted = set(case_filter)
        included = {name for name, firs in case_index.items() if wanted & set(firs)}

    for name in (isolated_names or []):
        if not name:
            continue
        # An unlinked person is shown unless a case filter is active and
        # excludes them. Two kinds arrive here: a hand-added person, who
        # belongs to no FIR and so can never satisfy a case selection, and a
        # lone accused, who belongs to exactly one. Testing membership rather
        # than testing `filtering` covers both: the first is excluded by
        # having no FIR, the second is shown when its own case is selected.
        # Dropping every isolated name while a filter was active hid the
        # second kind from the case that named it.
        if filtering and name not in included:
            continue
        graph.add_node(name, node_type=entity_types.get(name, "person"))

    for (u, v) in ledger.pairs():
        if filtering and (u not in included or v not in included):
            continue
        assertions = ledger.for_pair(u, v)
        visible = [x for x in assertions if include_hypotheses or not x.is_hypothesis]
        visible = [x for x in visible if x.verification != "rejected"]
        if not visible:
            continue
        confidence = combine_confidence(visible)
        if confidence < min_confidence:
            continue

        strongest = max(visible, key=lambda x: x.effective_confidence())
        for name in (u, v):
            if name not in graph:
                graph.add_node(name, node_type=entity_types.get(name, "person"))

        graph.add_edge(
            u, v,
            relation=strongest.predicate,
            source=strongest.source_ref,
            confidence=confidence,
            tier=ledger.tier_for_pair(u, v),
            source_count=len({x.source_key for x in visible}),
            event_count=len(visible),
            method=strongest.method,
            verification=ledger.verification_state(u, v),
        )
    return graph
