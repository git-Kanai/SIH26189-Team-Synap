"""
Entity model. An identity is an object with a stable ID and an alias set,
not a bare display string.

Keying by display name alone leaves "Anil Sharma" from an FIR and
"A. Sharma" from a CDR as two unrelated nodes. Every mention is instead
folded into an Entity carrying all the spellings it has been seen under
plus the hard identifiers (phone/account/address) observed alongside it.

Two constraints keep this compatible with the existing GUI and data:

1. An entity's ID is derived from its name alone, NOT from its type. The CDR
   adapter tags entities as type "phone" even when they are named after a
   person, so including type in the ID would split one person into two. Name
   alone reproduces the old "same name == same node" behaviour, which makes
   loading a pre-resolution cases.json lossless.
2. Merging is union-find over *decisions*, never destructive. The underlying
   mention-level entities are always retained, so any merge is undone by
   dropping the decision and rebuilding.
"""

import re
from dataclasses import dataclass, field

# Which type label wins when sources disagree about the same entity. "phone"
# is lowest because the CDR adapter applies it indiscriminately to whoever
# happens to be on the call, including named people.
TYPE_PRIORITY = {
    "person": 4,
    "organization": 3,
    "vehicle": 3,
    "location": 3,
    "phone": 1,
    "unknown": 0,
}


def entity_id_for(name):
    slug = re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")
    return f"e_{slug or 'unknown'}"


@dataclass
class Entity:
    id: str
    canonical_name: str
    entity_type: str = "person"
    aliases: set = field(default_factory=set)
    identifiers: dict = field(default_factory=dict)
    attributes: dict = field(default_factory=dict)
    source_refs: set = field(default_factory=set)

    def add_identifier(self, kind, value):
        if not value:
            return
        value = str(value).strip()
        if not value:
            return
        self.identifiers.setdefault(kind, set()).add(value)

    def identifier_values(self, kind):
        return self.identifiers.get(kind, set())

    def absorb(self, other):
        """Folds another entity's aliases/identifiers/sources into this one.
        The canonical name is left alone; the caller picks the survivor."""
        self.aliases |= other.aliases | {other.canonical_name}
        for kind, values in other.identifiers.items():
            self.identifiers.setdefault(kind, set()).update(values)
        self.source_refs |= other.source_refs
        for key, value in other.attributes.items():
            self.attributes.setdefault(key, value)
        if TYPE_PRIORITY.get(other.entity_type, 0) > TYPE_PRIORITY.get(self.entity_type, 0):
            self.entity_type = other.entity_type

    def copy(self):
        return Entity(
            id=self.id,
            canonical_name=self.canonical_name,
            entity_type=self.entity_type,
            aliases=set(self.aliases),
            identifiers={k: set(v) for k, v in self.identifiers.items()},
            attributes=dict(self.attributes),
            source_refs=set(self.source_refs),
        )

    def to_dict(self):
        return {
            "id": self.id,
            "canonical_name": self.canonical_name,
            "entity_type": self.entity_type,
            "aliases": sorted(self.aliases),
            "identifiers": {k: sorted(v) for k, v in self.identifiers.items()},
            "attributes": self.attributes,
            "source_refs": sorted(self.source_refs),
        }


class EntityStore:
    """Holds mention-level entities plus the merge decisions layered on top.

    `canonical_*` accessors always answer in terms of the post-merge view; the
    raw per-mention entities stay untouched underneath so merges stay reversible.
    """

    def __init__(self):
        self._entities = {}
        self._parent = {}
        self._canonical = {}
        self._dirty = True

    # -- building -----------------------------------------------------------

    def upsert(self, name, entity_type="person", identifiers=None, source_ref=None,
               attributes=None):
        name = (name or "").strip()
        if not name:
            return None
        eid = entity_id_for(name)
        entity = self._entities.get(eid)
        if entity is None:
            entity = Entity(id=eid, canonical_name=name, entity_type=entity_type or "person")
            entity.aliases.add(name)
            self._entities[eid] = entity
            self._parent[eid] = eid
        else:
            entity.aliases.add(name)
            if TYPE_PRIORITY.get(entity_type, 0) > TYPE_PRIORITY.get(entity.entity_type, 0):
                entity.entity_type = entity_type

        for kind, value in (identifiers or {}).items():
            if isinstance(value, (set, list, tuple)):
                for v in value:
                    entity.add_identifier(kind, v)
            else:
                entity.add_identifier(kind, value)

        if source_ref:
            entity.source_refs.add(source_ref)
        for key, value in (attributes or {}).items():
            if value not in (None, ""):
                entity.attributes.setdefault(key, value)

        self._dirty = True
        return entity

    def all_mentions(self):
        return list(self._entities.values())

    def get(self, entity_id):
        return self._entities.get(entity_id)

    def id_for_name(self, name):
        return entity_id_for(name)

    def has_name(self, name):
        return entity_id_for(name) in self._entities

    # -- merging ------------------------------------------------------------

    def _find(self, eid):
        parent = self._parent.get(eid, eid)
        while parent != self._parent.get(parent, parent):
            parent = self._parent.get(parent, parent)
        # path compression, so repeated canonical lookups stay cheap
        while self._parent.get(eid, eid) != parent:
            nxt = self._parent.get(eid, eid)
            self._parent[eid] = parent
            eid = nxt
        return parent

    @staticmethod
    def _name_authority(entity):
        """How authoritative an entity's spelling is, for picking the surviving
        display name. A name as written in a case file outranks one taken from
        a telecom or bank export: subscriber and account names are frequently
        abbreviated or misspelt."""
        from_case_file = any(str(ref).startswith("FIR ") for ref in entity.source_refs)
        return (
            1 if from_case_file else 0,
            len(entity.source_refs),
            len(entity.canonical_name),
        )

    def merge(self, id_a, id_b):
        """Unions two entities, keeping the more authoritative spelling."""
        if id_a not in self._entities or id_b not in self._entities:
            return None
        root_a, root_b = self._find(id_a), self._find(id_b)
        if root_a == root_b:
            return root_a

        ent_a, ent_b = self._entities[root_a], self._entities[root_b]
        if self._name_authority(ent_b) > self._name_authority(ent_a):
            keep, drop = root_b, root_a
        else:
            keep, drop = root_a, root_b
        self._parent[drop] = keep
        self._dirty = True
        return keep

    def apply_decisions(self, decisions):
        """decisions: list of {'a': id, 'b': id, 'decision': 'accepted'|'rejected'}.
        Only accepted ones union; rejected are recorded elsewhere so the
        resolver can stop re-proposing them."""
        for decision in decisions or []:
            if decision.get("decision") != "accepted":
                continue
            a, b = decision.get("a"), decision.get("b")
            if a and b:
                self.merge(a, b)

    # -- canonical view -----------------------------------------------------

    def _rebuild(self):
        canonical = {}
        for eid, entity in self._entities.items():
            root = self._find(eid)
            if root not in canonical:
                base = self._entities[root].copy()
                canonical[root] = base
            if eid != root:
                canonical[root].absorb(entity)
        self._canonical = canonical
        self._dirty = False

    def _ensure(self):
        if self._dirty:
            self._rebuild()

    def canonical_entities(self):
        self._ensure()
        return list(self._canonical.values())

    def canonical_id(self, entity_id):
        self._ensure()
        return self._find(entity_id) if entity_id in self._entities else None

    def canonical_entity_for_name(self, name):
        self._ensure()
        eid = entity_id_for(name)
        if eid not in self._entities:
            return None
        return self._canonical.get(self._find(eid))

    def canonical_name_for(self, name):
        """The single display name every source spelling collapses to. The rest
        of the app routes names through this function. The graph keeps display
        names as node keys, so a merge shows up as two nodes becoming one
        without any other code needing to know about entity IDs."""
        entity = self.canonical_entity_for_name(name)
        return entity.canonical_name if entity is not None else (name or "").strip()

    def merged_group(self, name):
        """Every raw spelling that resolves to the same entity as `name`."""
        self._ensure()
        eid = entity_id_for(name)
        if eid not in self._entities:
            return []
        root = self._find(eid)
        return sorted(
            self._entities[other].canonical_name
            for other in self._entities
            if self._find(other) == root
        )

    def is_merged(self, name):
        return len(self.merged_group(name)) > 1
