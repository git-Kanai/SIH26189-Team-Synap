"""
Intelligence engine: one object owning the derived view of the case file.

Everything derived from the raw sources lives here (entities, assertions,
resolution proposals, roles, disruption sets, leads, case linkage, a
timeline) rather than inline in MainWindow.

The rebuild path is split in two:

  rebuild()        re-derives everything from the raw sources. Needed when
                   the underlying data changes: a new case, an import, a
                   merge.
  rebuild_graph()  re-projects only the graph from the existing ledger. Used
                   by the confidence slider, which changes what is *shown*
                   without changing what is *known*, and stays cheap enough
                   to drive from a slider drag.
"""

from core.caserefs import fir_sort_key
from core.derive import derive
from core.assertions import project_to_graph
from core import resolution
from analytics import disruption as disruption_mod
from analytics import leads as leads_mod
from analytics import roles as roles_mod
from analytics import linkage as linkage_mod
from analytics import temporal as temporal_mod
from analytics import geospatial as geospatial_mod

DEFAULT_KEY_PLAYER_COUNT = 3


def empty_decisions():
    return {"merges": [], "verifications": []}


class IntelligenceEngine:
    def __init__(self):
        self.model = None
        self.graph = None
        self.role_map = {}
        self.network_analysis = {}
        self.disruption = {}
        self.leads = []
        self.case_links = []
        self.timeline = []
        self.succession = []
        self.colocations = []
        self.notable_colocations = []
        self.location_pings = []
        self.merge_candidates = []
        self.run_log = []
        self.decisions = empty_decisions()

        self.min_confidence = 0.0
        self.show_hypotheses = False
        self.key_player_count = DEFAULT_KEY_PLAYER_COUNT
        # None = every case (the default); a set of FIR numbers restricts the
        # graph to those cases' people and the evidence between them; an empty
        # set (every FIR deselected) shows nothing. See project_to_graph().
        self.case_filter = None

        self._cases = []
        self._ingested_records = []

    # -- derivation ----------------------------------------------------------

    def rebuild(self, cases=None, unlinked_people=None, manual_links=None,
                ingested_records=None, person_details_extra=None, decisions=None):
        if decisions is not None:
            self.decisions = decisions or empty_decisions()
        self._cases = cases or []
        self._ingested_records = ingested_records or []

        self.model = derive(
            cases=cases,
            unlinked_people=unlinked_people,
            manual_links=manual_links,
            ingested_records=ingested_records,
            person_details_extra=person_details_extra,
        )
        self.model.store.apply_decisions(self.decisions.get("merges", []))
        self.model.ledger.set_resolver(self.model.store.canonical_name_for)
        self._apply_verifications()

        self.rebuild_graph()
        self.refresh_proposals()
        # refresh_proposals() fills merge_candidates, which the run log
        # reports on, so the log is written once more now that it is accurate.
        self._record_run_log()

    def _apply_verifications(self):
        for record in self.decisions.get("verifications", []):
            u, v, state = record.get("u"), record.get("v"), record.get("state")
            if u and v and state:
                self.model.ledger.verify_pair(u, v, state)

    def rebuild_graph(self):
        """Re-projects the graph and everything computed from it."""
        if self.model is None:
            return
        self.graph = project_to_graph(
            self.model.ledger,
            min_confidence=self.min_confidence,
            isolated_names=self.model.canonical_isolated(),
            entity_types=self.model.canonical_entity_types(),
            case_filter=self.case_filter,
            case_index=self.model.canonical_case_index(),
        )
        self._recompute_analytics()
        if self.show_hypotheses:
            self._overlay_hypotheses()

    def _overlay_hypotheses(self):
        """Draws predicted links onto the graph for display only.

        Added after the analytics run, never before: a hypothesis must not
        feed back into centrality, disruption or the next round of link
        prediction, or the tool treats its own guesses as evidence.
        """
        for lead in self.leads:
            u, v = lead["u"], lead["v"]
            if self.graph.has_edge(u, v):
                continue
            self.graph.add_edge(
                u, v,
                relation="predicted link",
                source="inference",
                confidence=leads_mod.lead_confidence(lead),
                tier="hypothesis",
                source_count=0,
                event_count=0,
                method="inference",
                verification="unverified",
                common_neighbors=lead["common_neighbors"],
            )

    def _recompute_analytics(self):
        graph = self.graph
        self.role_map = roles_mod.classify(graph)
        self.network_analysis = self._network_analysis_from_roles(graph, self.role_map)
        self.disruption = disruption_mod.summarize_disruption(graph, k=self.key_player_count)
        self.leads = leads_mod.predict_links(graph)
        self.case_links = linkage_mod.link_cases(self._cases)
        self.timeline = temporal_mod.build_timeline(
            self.model.ledger,
            self.model.canonical_entity_types(),
            self.model.canonical_isolated(),
        )
        self.succession = temporal_mod.detect_succession(self.timeline)
        self.location_pings = geospatial_mod.location_pings(self._ingested_records)
        self.colocations = geospatial_mod.find_colocations(self._ingested_records)
        self.notable_colocations = geospatial_mod.undocumented_colocations(
            self.colocations, self.model.ledger)
        self._record_run_log()

    def _record_run_log(self):
        """One line per analysis, describing what this rebuild found.

        Nil results are reported explicitly rather than omitted: "no case
        pairs above threshold" is the correct output for crime linkage over
        disjoint sections.

        In memory only. Nothing here is persisted: it describes a derivation,
        and derived state must never be written back to cases.json.
        """
        graph = self.graph
        nodes = graph.number_of_nodes() if graph is not None else 0
        edges = graph.number_of_edges() if graph is not None else 0
        entities = len(self.model.store.canonical_entities()) if self.model else 0

        irregular = {"entity": "entities"}

        def plural(count, noun):
            if count == 1:
                return f"{count} {noun}"
            return f"{count} {irregular.get(noun, noun + 's')}"

        fragmentation = (self.disruption or {}).get("set_effect")
        merges = sum(1 for d in self.decisions.get("merges", [])
                     if d.get("decision") == "accepted")

        self.run_log = [
            ("Derive", f"{plural(entities, 'entity')} and {plural(edges, 'link')} "
                       f"from {plural(len(self._cases), 'case')} and "
                       f"{plural(len(self._ingested_records), 'imported source')}"),
            ("Resolve identities",
             f"{plural(len(self.merge_candidates), 'candidate pair')} awaiting review"
             + (f", {merges} merge(s) applied" if merges else "")),
            ("Roles",
             f"{plural(sum(1 for d in self.role_map.values() if d.get('flags')), 'entity')} "
             f"flagged across {plural(nodes, 'node')}"),
            ("Key player set",
             f"fragmentation {fragmentation['after']['fragmentation']:.2f} at k={self.key_player_count}"
             if fragmentation else "not enough structure to compute a removal set"),
            ("Link prediction",
             f"{plural(len(self.leads), 'candidate link')} from shared associates"),
            ("Co-location",
             f"{plural(len(self.notable_colocations), 'undocumented meeting')} "
             f"from {plural(len(self.location_pings), 'located ping')}"),
            ("Crime linkage",
             f"{plural(len(self.case_links), 'case pair')} matched on sections, station and timing"
             if self.case_links else "no case pairs above threshold (sections disjoint)"),
            ("Timeline",
             f"{plural(len(self.timeline), 'year slice')}, "
             f"{plural(len(self.succession), 'succession event')}"),
        ]

    @staticmethod
    def _network_analysis_from_roles(graph, role_map):
        """Reshapes role data into the {betweenness, eigenvector, community,
        is_bridge} form the profile views already read, so those views keep
        working untouched."""
        analysis = {}
        communities = {}
        if graph is not None and graph.number_of_nodes():
            try:
                import networkx as nx
                found = nx.community.louvain_communities(graph, seed=42)
            except Exception:
                found = [set(graph.nodes())]
            for idx, members in enumerate(found):
                for member in members:
                    communities[member] = idx

        for name, data in (role_map or {}).items():
            analysis[name] = {
                "betweenness": data["betweenness"],
                "eigenvector": data["eigenvector"],
                "community": communities.get(name, 0),
                "is_bridge": data["is_gatekeeper"],
                "role": data["role"],
                "covert_ratio": data["covert_ratio"],
                "flags": data["flags"],
            }
        return analysis

    # -- resolution ----------------------------------------------------------

    def refresh_proposals(self):
        if self.model is None:
            self.merge_candidates = []
            return
        rejected = [
            (d["a"], d["b"]) for d in self.decisions.get("merges", [])
            if d.get("decision") == "rejected"
        ]
        self.merge_candidates = resolution.propose_merges(self.model.store, rejected_pairs=rejected)

    def _record_merge_decision(self, candidate, decision):
        entry = {
            "a": candidate.id_a,
            "b": candidate.id_b,
            "decision": decision,
            "score": candidate.score,
            "probability": candidate.probability,
            "names": [candidate.name_a, candidate.name_b],
            "reasons": candidate.reasons,
        }
        pair = {candidate.id_a, candidate.id_b}
        self.decisions.setdefault("merges", [])
        self.decisions["merges"] = [
            d for d in self.decisions["merges"] if {d.get("a"), d.get("b")} != pair
        ]
        self.decisions["merges"].append(entry)

    def accept_merge(self, candidate):
        self._record_merge_decision(candidate, "accepted")

    def reject_merge(self, candidate):
        self._record_merge_decision(candidate, "rejected")

    def undo_merge(self, name):
        """Drop every accepted merge that built `name`'s identity.

        Undoing deletes decisions, never repairs records: the mention-level
        entities were never touched, so a rebuild without the decision is the
        case file as it stood before the merge. Rejections are kept, so the
        analyst's "these are different people" still holds.

        Mutates `self.decisions` in place, which is the same dict the caller
        persists. Returns how many decisions were removed.
        """
        if self.model is None:
            return 0
        group = self.merged_names(name)
        ids = {self.model.store.id_for_name(n) for n in group}
        merges = self.decisions.get("merges", [])
        kept = [
            d for d in merges
            if not (d.get("decision") == "accepted" and {d.get("a"), d.get("b")} <= ids)
        ]
        self.decisions["merges"] = kept
        return len(merges) - len(kept)

    def merged_names(self, name):
        if self.model is None:
            return []
        return self.model.store.merged_group(name)

    def canonical_name(self, name):
        if self.model is None:
            return name
        return self.model.store.canonical_name_for(name)

    # -- evidence ------------------------------------------------------------

    def evidence_for_pair(self, u, v):
        if self.model is None:
            return None
        return self.model.ledger.summary_for_pair(u, v)

    def set_verification(self, u, v, state):
        if self.model is None:
            return
        self.model.ledger.verify_pair(u, v, state)
        pair = {u, v}
        self.decisions.setdefault("verifications", [])
        self.decisions["verifications"] = [
            d for d in self.decisions["verifications"] if {d.get("u"), d.get("v")} != pair
        ]
        self.decisions["verifications"].append({"u": u, "v": v, "state": state})

    def entity_for(self, name):
        if self.model is None:
            return None
        return self.model.store.canonical_entity_for_name(name)

    # -- output --------------------------------------------------------------

    def extra_recommendations(self):
        """Recommendations from the analytics modules, for the Suspicious
        Patterns list."""
        items = []
        items.extend(roles_mod.to_recommendations(self.role_map))
        items.extend(leads_mod.to_recommendations(self.leads))
        items.extend(linkage_mod.to_recommendations(self.case_links))
        items.extend(temporal_mod.to_recommendations(self.succession))
        items.extend(geospatial_mod.to_recommendations(self.notable_colocations))
        return items

    def ai_context(self):
        from ai_assistant import build_context
        if self.model is None:
            return ""
        return build_context(
            graph=self.graph,
            ledger=self.model.ledger,
            store=self.model.store,
            role_map=self.role_map,
            cases=self._cases,
            disruption_summary=self.disruption,
        )

    def stats(self):
        if self.graph is None:
            return {}
        return disruption_mod.network_stats(self.graph)

    def available_fir_numbers(self):
        return sorted({c.get("fir_number", "?") for c in self._cases}, key=fir_sort_key)
