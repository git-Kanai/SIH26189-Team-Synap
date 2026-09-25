// Ask the Case File, questions answered only from the evidence ledger, with
// the FIR or file behind each claim.

import { useState } from "react";
import * as api from "../api";
import { Icon } from "../Icon";
import { useNodes } from "../queries";
import * as a from "../state/actions";
import { getState } from "../state/store";
import { Button, ScrollPage } from "../ui/Page";

// The desktop's placeholder still says the key comes from GEMINI_API_KEY; the
// key has been entered in the app for a while now, so this says where.
const PLACEHOLDER = "Answers appear here.\n\n"
  + "Needs an AI provider and key — Tools → AI Provider and Key (Ctrl+Shift+K).";

export function AskView() {
  const nodes = useNodes();
  const [question, setQuestion] = useState("");
  const [subject, setSubject] = useState("");
  const [output, setOutput] = useState(PLACEHOLDER);
  const [busy, setBusy] = useState(false);
  const names = (nodes.data ?? []).map((n) => n.name);
  const chosen = names.includes(subject) ? subject : names[0] ?? "";

  const run = async (waiting: string, call: () => Promise<string>) => {
    if (!(await a.requireAi())) return;
    setOutput(waiting);
    setBusy(true);
    try {
      setOutput(await call());
    } catch (err) {
      setOutput(`Could not complete the request.\n\n${err instanceof Error ? err.message : err}\n\n`
        + "If this is about the API key, open Tools → AI Provider and Key (Ctrl+Shift+K).");
    } finally {
      setBusy(false);
    }
  };

  const ask = () => {
    const q = question.trim();
    if (!q) return;
    const { projection, k } = getState();
    void run("Thinking...", async () => (await api.askCaseFile(q, projection, k)).answer);
  };

  const brief = () => {
    if (!chosen) return;
    const { projection, k } = getState();
    void run(`Writing a briefing on ${chosen}...`,
      async () => (await api.briefOn(chosen, projection, k)).briefing);
  };

  return (
    <ScrollPage className="ask" about={
      "Ask questions in plain language. Answers are generated only from the evidence "
      + "ledger and cite the FIR or file each claim comes from — the model is given the "
      + "case data and instructed to say when something is not in it, rather than "
      + "answering from general knowledge."}>
      <div className="control-row ask-bar">
        <label className="ask-field grow" htmlFor="ask-input">
          <Icon name="ask" size={14} />
          <input id="ask-input" className="line-edit grow" value={question}
            aria-label="Question"
            placeholder="e.g. Who connects Anil Sharma to Sarbani Das, and how strong is that evidence?"
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") ask();
            }} />
          <kbd aria-hidden="true">Enter</kbd>
        </label>
        <Button primary onClick={ask} disabled={busy}>Ask</Button>
      </div>
      <div className="control-row brief-row">
        <label htmlFor="brief-subject">Or generate a briefing on:</label>
        <select id="brief-subject" className="combo grow" value={chosen}
          onChange={(e) => setSubject(e.target.value)}>
          {names.map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        <Button onClick={brief} disabled={busy}>Generate briefing</Button>
      </div>
      <pre className={`text-browser ask-output ${output === PLACEHOLDER ? "idle" : ""} ${busy ? "busy" : ""}`}
        aria-live="polite" aria-busy={busy}><span className="ask-text">{output}</span></pre>
    </ScrollPage>
  );
}
