"""
Identity resolution: deciding when two records describe the same person.

Analysis over an unresolved graph produces confident nonsense, since "Anil
Sharma", "A. Sharma" and "Anil Kumar Sharma" sit in it as three unconnected
people.

Scoring follows the Fellegi-Sunter model of probabilistic record linkage (the
method behind census and law-enforcement data matching). Each comparable field
contributes a log-likelihood weight:

    agreement    ->  log2(m / u)
    disagreement ->  log2((1 - m) / (1 - u))

where m = P(field agrees | same person) and u = P(field agrees | different
people). A field missing on either side contributes nothing rather than
counting against the match, the standard treatment for missing data and
necessary here because most FIR records carry a name and nothing else.

Weights sum to a score in bits; the score is turned into a posterior probability
against a prior that a random pair matches. Everything above the review
threshold is shown to a human and nothing merges without a decision, so the
output is a proposal queue, not an automatic rewrite of the data.

Name comparison is tuned for Indian names rather than using stock Soundex,
which is built around English orthography. The phonetic key folds the
transliteration variants that occur in Indian police records: aspirated
consonants (Adhikary/Adhikari, Dutta/Dutt), sh/s, v/w, z/j, and vowel-length
spellings (Meena/Mina).
"""

import functools
import math
import re
from dataclasses import dataclass, field

HONORIFICS = {
    "shri", "sri", "smt", "smti", "mr", "mrs", "ms", "miss", "dr", "prof",
    "md", "mohd", "mohammad", "mohammed", "muhammad", "sardar", "kumari",
    "late", "sh", "st", "col", "capt", "maj", "adv", "er",
}

RELATION_MARKERS = re.compile(r"\b([swdc])\s*[/\\]\s*o\b.*$", re.IGNORECASE)

_DIGRAPHS = [
    ("chh", "c"), ("sch", "s"), ("bh", "b"), ("ph", "f"), ("dh", "d"),
    ("th", "t"), ("kh", "k"), ("gh", "g"), ("jh", "j"), ("ch", "c"),
    ("sh", "s"), ("zh", "j"), ("ck", "k"), ("qu", "k"), ("x", "ks"),
]

_VOWEL_GROUPS = [
    ("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"),
    ("ai", "e"), ("ay", "e"), ("ei", "e"), ("ey", "e"),
    ("au", "o"), ("ou", "o"), ("ow", "o"),
]

VOWELS = set("aeiou")


def strip_relation_suffix(name):
    """Removes trailing 'S/o Ram Prasad' style patronymics, which FIR name
    fields frequently carry inline."""
    return RELATION_MARKERS.sub("", name or "").strip(" ,-")


def normalize_name(name):
    name = strip_relation_suffix(name or "")
    name = name.lower()
    name = re.sub(r"[^a-z\s.]", " ", name)
    name = name.replace(".", " ")
    tokens = [t for t in name.split() if t]
    tokens = [t for t in tokens if t not in HONORIFICS]
    return " ".join(tokens)


def name_tokens(name):
    return [t for t in normalize_name(name).split() if t]


def is_initial(token):
    return len(token) == 1


@functools.lru_cache(maxsize=16384)
def indic_phonetic_key(token):
    """A phonetic skeleton that survives the transliteration variance in Indian
    names. Dutta/Dutt -> 'dt'; Adhikary/Adhikari -> 'adkr'; Sharma/Sarma ->
    'srm'; Mohammed/Muhammad -> 'mhmd'.

    Cached because it is a pure str -> str function called from inside the
    pairwise comparison loop: a single rebuild at 25x the sample data invoked
    it 174,849 times over a vocabulary of a few hundred distinct tokens.
    """
    t = (token or "").lower()
    if not t:
        return ""
    for src, dst in _DIGRAPHS:
        t = t.replace(src, dst)
    for src, dst in _VOWEL_GROUPS:
        t = t.replace(src, dst)
    t = t.replace("w", "v").replace("z", "j").replace("q", "k")
    t = re.sub(r"y", "i", t)
    t = re.sub(r"(.)\1+", r"\1", t)          # collapse doubled letters
    if not t:
        return ""
    head, rest = t[0], t[1:]
    rest = "".join(ch for ch in rest if ch not in VOWELS)
    key = (head + rest)[:6]
    return key


def phonetic_key_set(name):
    return {indic_phonetic_key(t) for t in name_tokens(name) if not is_initial(t)}


def jaro(s1, s2):
    if s1 == s2:
        return 1.0
    len1, len2 = len(s1), len(s2)
    if len1 == 0 or len2 == 0:
        return 0.0
    window = max(len1, len2) // 2 - 1
    if window < 0:
        window = 0

    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0
    for i in range(len1):
        start, end = max(0, i - window), min(i + window + 1, len2)
        for j in range(start, end):
            if s2_matches[j] or s1[i] != s2[j]:
                continue
            s1_matches[i] = s2_matches[j] = True
            matches += 1
            break
    if matches == 0:
        return 0.0

    transpositions = 0
    k = 0
    for i in range(len1):
        if not s1_matches[i]:
            continue
        while not s2_matches[k]:
            k += 1
        if s1[i] != s2[k]:
            transpositions += 1
        k += 1
    transpositions //= 2

    return (matches / len1 + matches / len2 + (matches - transpositions) / matches) / 3


def jaro_winkler(s1, s2, prefix_scale=0.1):
    score = jaro(s1, s2)
    prefix = 0
    for a, b in zip(s1, s2):
        if a != b:
            break
        prefix += 1
        if prefix == 4:
            break
    return score + prefix * prefix_scale * (1 - score)


def token_set_similarity(name_a, name_b):
    """Order-invariant name similarity that understands initials: 'Sharma Anil'
    matches 'Anil Sharma', and 'A. Sharma' partially matches 'Anil Sharma'."""
    tokens_a, tokens_b = name_tokens(name_a), name_tokens(name_b)
    if not tokens_a or not tokens_b:
        return 0.0

    long_a = [t for t in tokens_a if not is_initial(t)] or tokens_a
    long_b = [t for t in tokens_b if not is_initial(t)] or tokens_b

    used = set()
    total = 0.0
    # Hoisted out of the loops: the key of `token` does not change as the inner
    # loop walks long_b, and the keys of long_b do not change at all. The
    # original line computed indic_phonetic_key three times per candidate
    # pair, two of them for the same token in one expression.
    keys_b = [indic_phonetic_key(t) for t in long_b]
    for token in long_a:
        key_a = indic_phonetic_key(token)
        best, best_idx = 0.0, None
        for idx, other in enumerate(long_b):
            if idx in used:
                continue
            score = jaro_winkler(token, other)
            if key_a and key_a == keys_b[idx]:
                score = max(score, 0.94)
            if score > best:
                best, best_idx = score, idx
        if best_idx is not None:
            used.add(best_idx)
        total += best
    return total / max(len(long_a), len(long_b))


def initials_compatible(name_a, name_b):
    """True when one name abbreviates the other ('A. Sharma' vs 'Anil Sharma')."""
    tokens_a, tokens_b = name_tokens(name_a), name_tokens(name_b)
    if not tokens_a or not tokens_b:
        return False
    if not any(is_initial(t) for t in tokens_a + tokens_b):
        return False
    short, long_ = (tokens_a, tokens_b) if len(tokens_a) <= len(tokens_b) else (tokens_b, tokens_a)
    long_pool = list(long_)
    for token in short:
        matched = None
        for candidate in long_pool:
            if is_initial(token):
                if candidate.startswith(token):
                    matched = candidate
                    break
            elif candidate == token or jaro_winkler(token, candidate) >= 0.9:
                matched = candidate
                break
        if matched is None:
            return False
        long_pool.remove(matched)
    return True


# ---------------------------------------------------------------------------
# Fellegi-Sunter field weights.
#
# m = P(agree | same entity), u = P(agree | different entities). u is roughly
# how often the field collides by chance, so identifiers are worth far more
# bits than a name. These are hand-set priors appropriate to small case-file
# datasets, not estimates trained by EM on a labelled corpus.
# ---------------------------------------------------------------------------

FIELD_PARAMS = {
    "phone":          {"m": 0.95, "u": 0.00010},
    "account":        {"m": 0.92, "u": 0.00015},
    "address":        {"m": 0.70, "u": 0.01000},
    "name_phonetic":  {"m": 0.90, "u": 0.00600},
    "name_fuzzy":     {"m": 0.85, "u": 0.01500},
    "initials":       {"m": 0.45, "u": 0.01000},
    "shared_context": {"m": 0.60, "u": 0.06000},
}

NAME_FUZZY_THRESHOLD = 0.86
REVIEW_THRESHOLD_BITS = 6.0
STRONG_THRESHOLD_BITS = 14.0
# Prior odds that an arbitrary pair of records in one case file refers to the
# same person. Case files are small and duplicate-prone, so 1:100 is a truer
# starting point here than the much flatter prior used for population registers.
PRIOR_MATCH_ODDS = 1.0 / 100.0


def agreement_weight(field_name):
    p = FIELD_PARAMS[field_name]
    return math.log2(p["m"] / p["u"])


def disagreement_weight(field_name):
    p = FIELD_PARAMS[field_name]
    return math.log2((1 - p["m"]) / (1 - p["u"]))


def score_to_probability(bits, prior_odds=PRIOR_MATCH_ODDS):
    odds = prior_odds * (2 ** bits)
    if math.isinf(odds):
        return 1.0
    return odds / (1 + odds)


@dataclass
class MergeCandidate:
    id_a: str
    id_b: str
    name_a: str
    name_b: str
    score: float
    probability: float
    reasons: list = field(default_factory=list)

    @property
    def strength(self):
        if self.score >= STRONG_THRESHOLD_BITS:
            return "strong"
        return "review"

    def key(self):
        return tuple(sorted((self.id_a, self.id_b)))


def _shared(values_a, values_b):
    return (values_a or set()) & (values_b or set())


def compare(entity_a, entity_b):
    """Scores one pair. Returns (bits, reasons)."""
    bits = 0.0
    reasons = []

    for field_name, kind in (("phone", "phone"), ("account", "account")):
        a_vals = entity_a.identifier_values(kind)
        b_vals = entity_b.identifier_values(kind)
        if not a_vals or not b_vals:
            continue
        overlap = _shared(a_vals, b_vals)
        if overlap:
            bits += agreement_weight(field_name)
            reasons.append(f"Shared {kind}: {', '.join(sorted(overlap))}")
        else:
            bits += disagreement_weight(field_name)
            reasons.append(f"Different {kind} on record")

    a_addr = {x.lower() for x in entity_a.identifier_values("address")}
    b_addr = {x.lower() for x in entity_b.identifier_values("address")}
    if a_addr and b_addr:
        if _shared(a_addr, b_addr):
            bits += agreement_weight("address")
            reasons.append("Same address on record")
        else:
            bits += disagreement_weight("address")

    name_a, name_b = entity_a.canonical_name, entity_b.canonical_name
    keys_a, keys_b = phonetic_key_set(name_a), phonetic_key_set(name_b)
    phonetic_overlap = _shared(keys_a, keys_b)
    similarity = token_set_similarity(name_a, name_b)

    # Every applicable name signal is scored and the strongest one is taken.
    # Short-circuiting on the first match undervalues cases like "A. Sharma" vs
    # "Anil Sharma", where the phonetic overlap looks partial only because the
    # initial was excluded, but the initials test is conclusive.
    signals = []
    if phonetic_overlap and keys_a and keys_b:
        coverage = len(phonetic_overlap) / max(len(keys_a), len(keys_b))
        if coverage >= 0.99:
            signals.append((
                agreement_weight("name_phonetic"),
                f"Phonetically identical name (key '{'+'.join(sorted(phonetic_overlap))}')",
            ))
        elif phonetic_overlap in (keys_a, keys_b):
            # One name contains every part of the other plus more: a middle name
            # or expanded patronymic, which is an extension rather than a conflict.
            signals.append((
                agreement_weight("name_phonetic") * 0.9,
                "One name extends the other (extra name part, e.g. a middle name)",
            ))
        else:
            signals.append((
                agreement_weight("name_phonetic") * coverage,
                f"Partial phonetic name match ({int(coverage * 100)}% of name parts)",
            ))
    if similarity >= NAME_FUZZY_THRESHOLD:
        signals.append((
            agreement_weight("name_fuzzy"),
            f"Name similarity {similarity:.2f} (Jaro-Winkler)",
        ))
    if initials_compatible(name_a, name_b):
        signals.append((
            agreement_weight("initials"),
            "Initials consistent with the fuller name",
        ))

    if signals:
        best_bits, best_reason = max(signals, key=lambda s: s[0])
        bits += best_bits
        reasons.append(best_reason)
    else:
        bits += disagreement_weight("name_fuzzy")

    shared_sources = _shared(entity_a.source_refs, entity_b.source_refs)
    if shared_sources:
        bits += agreement_weight("shared_context")
        reasons.append(f"Appear in the same source: {', '.join(sorted(shared_sources)[:2])}")

    return bits, reasons


def _blocking_keys(entity):
    """Cheap keys used to avoid comparing every entity against every other.
    A pair is only scored if it collides on at least one key."""
    keys = set()
    for token in name_tokens(entity.canonical_name):
        key = indic_phonetic_key(token)
        if key:
            keys.add(f"pk:{key}")
        if is_initial(token):
            keys.add(f"in:{token}")
        else:
            keys.add(f"in:{token[0]}")
    for kind in ("phone", "account"):
        for value in entity.identifier_values(kind):
            keys.add(f"{kind}:{value}")
    return keys


def propose_merges(store, rejected_pairs=None, min_bits=REVIEW_THRESHOLD_BITS):
    """Scans the store and returns ranked merge proposals, highest first.

    Already-merged and explicitly-rejected pairs are skipped so the review queue
    shrinks as the analyst works through it instead of re-proposing decisions
    that have already been made.
    """
    rejected = {tuple(sorted(p)) for p in (rejected_pairs or [])}
    entities = store.canonical_entities()

    blocks = {}
    for entity in entities:
        for key in _blocking_keys(entity):
            blocks.setdefault(key, []).append(entity)

    seen = set()
    candidates = []
    for bucket in blocks.values():
        if len(bucket) < 2:
            continue
        for i in range(len(bucket)):
            for j in range(i + 1, len(bucket)):
                a, b = bucket[i], bucket[j]
                pair = tuple(sorted((a.id, b.id)))
                if pair in seen or pair in rejected:
                    continue
                seen.add(pair)
                bits, reasons = compare(a, b)
                if bits < min_bits:
                    continue
                candidates.append(MergeCandidate(
                    id_a=a.id, id_b=b.id,
                    name_a=a.canonical_name, name_b=b.canonical_name,
                    score=round(bits, 2),
                    probability=round(score_to_probability(bits), 4),
                    reasons=reasons,
                ))

    candidates.sort(key=lambda c: -c.score)
    return candidates
