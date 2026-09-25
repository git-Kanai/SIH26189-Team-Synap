"""
AI investigative layer: querying and summarising the case file in plain
language.

The model is never asked to supply facts of its own. Every prompt carries a
serialised view of the evidence ledger and instructs the model to answer only
from it and to cite the source of each claim. Links already carry provenance
and confidence (see core/assertions.py), so the retrieval base is structured
evidence and an answer traces back to an FIR number or a CSV row.

`adjudicate_merge()` is the one place the model is used for judgement rather
than retrieval. It returns a written justification alongside its verdict, and
the verdict is only ever a proposal put in front of the analyst. Nothing here
merges records or creates links.

The provider, model and key come from `ai_providers` and are chosen inside the
app rather than through the environment. Every function raises RuntimeError
when nothing is configured rather than degrading silently, so the GUI can
offer the manual path instead.
"""

import ai_providers

MAX_LINKS_IN_CONTEXT = 200
MAX_CASES_IN_CONTEXT = 60


# ---------------------------------------------------------------------------
# Context building: the grounding step
# ---------------------------------------------------------------------------

def build_context(graph=None, ledger=None, store=None, role_map=None, cases=None,
                  disruption_summary=None):
    """Serialises the evidence base into the text handed to the model.

    Terse and uniform: every link line ends with its sources, so a citation is
    available for any claim the model makes about that link.
    """
    lines = []

    if cases:
        lines.append("## CASES")
        for case in cases[:MAX_CASES_IN_CONTEXT]:
            accused = ", ".join(a.get("name", "") for a in case.get("accused", []))
            victims = ", ".join(v.get("name", "") for v in case.get("victims", []))
            sections = ", ".join(case.get("sections_of_law", []))
            lines.append(
                f"- FIR {case.get('fir_number')} ({case.get('year')}), "
                f"{case.get('police_station')}, {case.get('district')}; "
                f"sections: {sections or 'none recorded'}; "
                f"accused: {accused or 'none'}; victims: {victims or 'none'}"
            )
        lines.append("")

    if store is not None:
        lines.append("## ENTITIES")
        for entity in sorted(store.canonical_entities(), key=lambda e: e.canonical_name):
            bits = [f"- {entity.canonical_name} ({entity.entity_type})"]
            other_names = sorted(entity.aliases - {entity.canonical_name})
            if other_names:
                bits.append(f"also recorded as: {', '.join(other_names)}")
            for kind in ("phone", "account", "address"):
                values = entity.identifier_values(kind)
                if values:
                    bits.append(f"{kind}: {', '.join(sorted(values))}")
            if role_map and entity.canonical_name in role_map:
                data = role_map[entity.canonical_name]
                bits.append(f"role: {data['role']}, {data['degree']} direct links")
                if data.get("flags"):
                    bits.append("flags: " + "; ".join(data["flags"]))
            lines.append("; ".join(bits))
        lines.append("")

    if graph is not None and ledger is not None:
        lines.append("## LINKS (with evidence)")
        count = 0
        for u, v, data in graph.edges(data=True):
            if count >= MAX_LINKS_IN_CONTEXT:
                lines.append(f"... ({graph.number_of_edges() - count} more links omitted)")
                break
            sources = ", ".join(ledger.sources_for_pair(u, v)) or "unknown"
            lines.append(
                f"- {u} -- {v}: {data.get('relation', 'linked')}; "
                f"confidence {data.get('confidence', 0):.2f} ({data.get('tier', '?')}); "
                f"sources: {sources}"
            )
            count += 1
        lines.append("")

    if disruption_summary and disruption_summary.get("steps"):
        lines.append("## NETWORK DISRUPTION ANALYSIS")
        baseline = disruption_summary.get("baseline", {})
        lines.append(
            f"- Current network: {baseline.get('nodes')} people, "
            f"{baseline.get('components')} connected group(s), "
            f"largest group {baseline.get('largest_component')}."
        )
        for step in disruption_summary["steps"]:
            lines.append(
                f"- Removing {step['node']} (cumulative set {', '.join(step['cumulative_set'])}): "
                f"network splits into {step['components_after']} group(s), "
                f"largest becomes {step['largest_component_after']}."
            )
        lines.append("")

    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# Natural-language querying
# ---------------------------------------------------------------------------

QUERY_PROMPT = """You are an investigative analyst assistant working on a police
case file. Answer the question using ONLY the case data provided below.

Rules:
- Use only what is in the data. If the answer is not there, say so plainly and
  state what additional data would be needed. Never guess or fill gaps.
- Cite your evidence. When you state a link between people, name the source it
  came from (the FIR number or file name shown against that link).
- Distinguish certainty. A link marked "single_source" is one unverified claim;
  "corroborated" means independent sources agree. Say which you are relying on.
- Be concise and concrete. Short paragraphs or bullets, no preamble, no
  restating of the question.
- Do not speculate about guilt. Describe what the data shows and what it does
  not establish.

## CASE DATA
{context}

## QUESTION
{question}
"""


def answer_question(question, context):
    if not question or not question.strip():
        raise ValueError("No question provided.")
    if not context or not context.strip():
        raise ValueError("There is no case data to answer from yet.")

    return ai_providers.generate(
        QUERY_PROMPT.format(context=context, question=question.strip()),
        temperature=0.2,
    ).strip()


# ---------------------------------------------------------------------------
# Investigative briefing
# ---------------------------------------------------------------------------

BRIEFING_PROMPT = """You are writing a short investigative briefing note on one
subject, for a police officer who has not read the file.

Write these sections, and omit any section the data cannot support:
1. WHO — what the record establishes about this person, including any other
   names or identifiers they appear under.
2. NETWORK POSITION — who they are connected to and what that structure implies.
   If they are flagged as a broker or gatekeeper, explain what that means
   operationally.
3. EVIDENCE QUALITY — which of their links are corroborated by independent
   sources and which rest on a single unverified claim. Be direct about weak
   evidence.
4. OPEN QUESTIONS — what the file does not answer, and the specific next steps
   that would answer it.

Rules:
- Only use the data below. Cite FIR numbers or file names for every link claimed.
- Never assert guilt or criminality. Describe associations and evidence.
- Plain professional English. No markdown headers beyond the section names, no
  bullets longer than two lines.

## CASE DATA
{context}

## SUBJECT
{subject}
"""


def generate_briefing(subject, context):
    if not subject or not subject.strip():
        raise ValueError("No subject provided.")
    if not context or not context.strip():
        raise ValueError("There is no case data to brief from yet.")

    return ai_providers.generate(
        BRIEFING_PROMPT.format(context=context, subject=subject.strip()),
        temperature=0.3,
    ).strip()


# ---------------------------------------------------------------------------
# Merge adjudication
# ---------------------------------------------------------------------------

ADJUDICATION_SCHEMA_FIELDS = {
    "verdict": "same_person | different_people | insufficient_evidence",
    "confidence": "0.0 to 1.0",
    "reasoning": "two or three sentences",
}

ADJUDICATION_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {
            "type": "string",
            "enum": ["same_person", "different_people", "insufficient_evidence"],
        },
        "confidence": {"type": "number"},
        "reasoning": {"type": "string"},
    },
    "required": ["verdict", "confidence", "reasoning"],
}

ADJUDICATION_PROMPT = """Two records in a police case file may refer to the same
person. A statistical record-linkage model has already scored them; your job is
to give a second opinion using the surrounding context it cannot see.

Consider: Indian naming conventions (transliteration variants, initials,
patronymics, middle names), whether shared identifiers like a phone number are
decisive, and whether the two records appear in contexts that make them the same
person or clearly different people.

Be conservative. Wrongly merging two different people corrupts the investigation
more than leaving a duplicate. If the evidence is thin, say insufficient_evidence.

Return ONLY a JSON object with keys: verdict, confidence, reasoning.
verdict must be one of: same_person, different_people, insufficient_evidence.

## RECORD A
{record_a}

## RECORD B
{record_b}

## STATISTICAL ASSESSMENT
Score: {score} bits (posterior probability {probability})
Signals: {reasons}

## SURROUNDING CASE DATA
{context}
"""


def _describe_entity(entity):
    parts = [f"Name: {entity.canonical_name}", f"Type: {entity.entity_type}"]
    other = sorted(entity.aliases - {entity.canonical_name})
    if other:
        parts.append(f"Other spellings on record: {', '.join(other)}")
    for kind in ("phone", "account", "address"):
        values = entity.identifier_values(kind)
        if values:
            parts.append(f"{kind.capitalize()}: {', '.join(sorted(values))}")
    if entity.source_refs:
        parts.append(f"Appears in: {', '.join(sorted(entity.source_refs))}")
    return "\n".join(parts)


def adjudicate_merge(candidate, entity_a, entity_b, context=""):
    """Second opinion on one merge proposal. Returns
    {verdict, confidence, reasoning}: advice for the analyst, not an action."""
    prompt = ADJUDICATION_PROMPT.format(
        record_a=_describe_entity(entity_a),
        record_b=_describe_entity(entity_b),
        score=candidate.score,
        probability=candidate.probability,
        reasons="; ".join(candidate.reasons) or "none recorded",
        context=context[:6000],
    )
    # The call itself is allowed to raise: a rejected key or an unreachable
    # endpoint has to reach the analyst. An unparseable answer is different and
    # degrades to "insufficient evidence", the conservative verdict for a merge
    # decision.
    raw = ai_providers.generate(prompt, json_schema=ADJUDICATION_SCHEMA, temperature=0.1)
    try:
        parsed = ai_providers.parse_json_response(raw)
    except (ValueError, RuntimeError):
        return {"verdict": "insufficient_evidence", "confidence": 0.0,
                "reasoning": f"Could not parse the model response: {str(raw)[:200]}"}

    return {
        "verdict": parsed.get("verdict", "insufficient_evidence"),
        "confidence": float(parsed.get("confidence", 0.0) or 0.0),
        "reasoning": parsed.get("reasoning", "").strip(),
    }
