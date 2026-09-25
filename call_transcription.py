"""
Call recording -> language model -> transcript, in the original language, plus
an English translation.

Same shape as `fir_extraction`: a plain JSON-Schema contract, one call through
`ai_providers`, no vendor SDK imported here. The attachment is audio rather
than a page, and only Gemini accepts that directly (see `supports_audio` in
ai_providers; OpenAI would need Whisper, a different endpoint entirely, and
Anthropic takes no audio at all).

Two rules shape the prompt.

The original language is transcribed as it was spoken, in its own script: a
Hindi call comes back in Devanagari, not romanised and not pre-translated,
with the translation as a second field beside it. A case file quoting a
recording needs the words actually said. Code-switching (Hindi with English
words mixed in, which is how most real calls in India are spoken) is
transcribed as spoken rather than normalised to one language.

Speakers are numbered, never named. The model hears voices without knowing who
they are, so attributing a line to a name merely mentioned in the call would
be inventing evidence. Turns come back as "Speaker 1"/"Speaker 2" and the
analyst files the recording against a case or a person.
"""

import os

import ai_providers

TRANSCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "language": {
            "type": "string",
            "description": "Language actually spoken, in English "
                           "(e.g. 'Hindi', 'Bengali', 'Hindi and English').",
        },
        "transcript": {
            "type": "string",
            "description": "The call as spoken, in its own script, with "
                           "speaker labels and line breaks between turns.",
        },
        "translation": {
            "type": "string",
            "description": "English translation, same speaker labels and "
                           "turn structure.",
        },
        "summary": {
            "type": "string",
            "description": "Two or three sentences on what the call is about.",
        },
    },
    "required": ["language", "transcript", "translation", "summary"],
}

PROMPT = """You are transcribing an intercepted telephone call for a criminal
investigation case file.

Return JSON matching the schema exactly:

- "language": the language actually spoken. If the speakers mix languages
  (Hindi with English words, which is common), say so — e.g. "Hindi and
  English".
- "transcript": what was said, in the language it was said in, written in that
  language's own script. Hindi comes back in Devanagari, Bengali in Bengali
  script. Do NOT romanise it and do NOT translate it here. Keep code-switching
  exactly as spoken. Label turns "Speaker 1:", "Speaker 2:" and put each turn
  on its own line.
- "translation": an English translation of the same call, using the same
  speaker labels and the same turn structure, so the two can be read side by
  side.
- "summary": two or three sentences on what the call is about.

Rules:
- Never guess a speaker's real name, even if a name is spoken in the call.
  Speakers are "Speaker 1", "Speaker 2", and so on, in the order they first
  speak.
- Where audio is unclear, write [inaudible] rather than guessing the words.
- Transcribe what is said, including anything incriminating, without
  softening, summarising or omitting it — this is evidence, not a report.
- Return ONLY the JSON object. No commentary, no markdown fences.
"""

_MIME_TYPES = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".flac": "audio/flac",
    ".amr": "audio/amr",      # what a lot of Indian handset recorders produce
}

AUDIO_FILTER = ("Call recordings (*.mp3 *.wav *.m4a *.aac *.ogg *.opus "
                "*.flac *.amr)")


def transcribe_call(audio_path):
    """Sends one recording to the configured model and returns

        {"language": str, "transcript": str, "translation": str,
         "summary": str}

    Raises RuntimeError if no provider/key is configured, if the provider
    cannot take audio, or if the call fails; ValueError for an unsupported
    extension. Callers surface the message and let the analyst retry rather
    than crashing, the same contract as fir_extraction.
    """
    ai_providers.require_ready()

    ext = os.path.splitext(audio_path)[1].lower()
    mime_type = _MIME_TYPES.get(ext)
    if mime_type is None:
        raise ValueError(
            f"Unsupported audio type: {ext} "
            f"(expected {', '.join(sorted(_MIME_TYPES))})"
        )

    with open(audio_path, "rb") as f:
        audio_bytes = f.read()

    result = ai_providers.generate_json(
        PROMPT,
        json_schema=TRANSCRIPT_SCHEMA,
        temperature=0.1,
        attachment=(audio_bytes, mime_type),
        max_tokens=16384,        # a long call is a lot of text, twice over
    )

    # A missing key here means the model answered in a shape the schema did
    # not pin down; an empty string reads correctly in the UI, an exception
    # three layers up does not.
    return {
        "language": (result.get("language") or "Unknown").strip(),
        "transcript": (result.get("transcript") or "").strip(),
        "translation": (result.get("translation") or "").strip(),
        "summary": (result.get("summary") or "").strip(),
    }
