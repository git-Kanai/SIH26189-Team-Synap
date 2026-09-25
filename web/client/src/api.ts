// The only module that knows the API's URLs.

import type { LayoutKind } from "./generated/layouts";
import type {
  AiProvider, AiStatus, Bridge, CaseDetail, CaseRecord, Disruption, Dossier,
  EntityRow, EntityView, Explore, GraphPayload, Lead, LinkRow, MergeCandidate,
  Movement, NodeRow, Overview, OverviewFacts, PairEvidence, PathTrace, Patterns,
  Projection, Report, ResolvedIdentity, SourceRecord, SourceType, Timeline,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch {
    throw new ApiError(0, "The analysis server could not be reached. Is it running?");
  }
  if (!response.ok) {
    // FastAPI puts a human-readable explanation in `detail`; it was written to
    // be shown, so show it rather than a status code.
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        detail = `${body.detail[0].loc?.slice(-1)[0] ?? "input"}: ${body.detail[0].msg}`;
      }
    } catch {
      /* not JSON, keep the status line */
    }
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

function post<T>(url: string, body: unknown): Promise<T> {
  return request<T>(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function upload<T>(url: string, file: Blob): Promise<T> {
  return request<T>(url, {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
}

/** The desktop's default key-player set size. */
export const DEFAULT_K = 3;

/**
 * The projection as a query string.
 *
 * `cases` carries the tri-state onto the wire: omitted means every case, and
 * `cases=` with nothing after it means NO cases. An analyst who deselects every
 * FIR must see an empty graph, not the whole network.
 *
 * `k`, the key-player set size, is part of what the engine holds, so every
 * request carries it; otherwise requests at two sizes would keep evicting each
 * other from the server's one-projection cache.
 */
export function projectionQuery(p: Projection, k = DEFAULT_K): URLSearchParams {
  const q = new URLSearchParams();
  if (p.minConfidence > 0) q.set("min_confidence", String(p.minConfidence));
  if (p.cases !== null) q.set("cases", p.cases.join(","));
  if (p.hypotheses) q.set("hypotheses", "true");
  if (k !== DEFAULT_K) q.set("k", String(k));
  return q;
}

function withQuery(path: string, q: URLSearchParams): string {
  const s = q.toString();
  return s ? `${path}?${s}` : path;
}

// -- the graph ----------------------------------------------------------------

export function fetchCanvas(
  p: Projection,
  k: number,
  layout: LayoutKind,
  explore: Explore | null,
  known: Record<string, [number, number]>,
  year: number | null,
): Promise<GraphPayload> {
  return post<GraphPayload>(withQuery("/api/graph/view", projectionQuery(p, k)), {
    layout,
    known,
    root: explore?.root ?? null,
    depth: explore?.depth ?? 1,
    year,
  });
}

export function fetchPath(p: Projection, k: number, source: string, target: string): Promise<PathTrace> {
  const q = projectionQuery(p, k);
  q.set("source", source);
  q.set("target", target);
  return request<PathTrace>(`/api/path?${q}`);
}

export function fetchNodes(p: Projection, k: number): Promise<NodeRow[]> {
  return request(withQuery("/api/nodes", projectionQuery(p, k)));
}

export function photoUrl(name: string, version?: number | null): string {
  const base = `/api/photos/${encodeURIComponent(name)}`;
  return version ? `${base}?v=${version}` : base;
}

export function uploadPhoto(name: string, file: File): Promise<{ ok: boolean; photo_version: number }> {
  const q = new URLSearchParams({ filename: file.name });
  return upload(`/api/photos/${encodeURIComponent(name)}?${q}`, file);
}

// -- status and entities --------------------------------------------------------

export function fetchOverview(p: Projection, k: number): Promise<Overview> {
  return request<Overview>(withQuery("/api/overview", projectionQuery(p, k)));
}

export function fetchEntities(): Promise<EntityRow[]> {
  return request("/api/entities");
}

export function fetchEntity(name: string, p: Projection, k: number): Promise<EntityView> {
  return request<EntityView>(
    withQuery(`/api/entities/${encodeURIComponent(name)}`, projectionQuery(p, k)));
}

export function fetchDossier(name: string, p: Projection, k: number): Promise<Dossier> {
  return request<Dossier>(
    withQuery(`/api/entities/${encodeURIComponent(name)}/dossier`, projectionQuery(p, k)));
}

export function addPerson(person: {
  name: string; role: string; fir: string | null;
  address: string; phone: string; aliases: string; notes: string;
}): Promise<unknown> {
  return post("/api/people", person);
}

// -- cases and sources ------------------------------------------------------------

export function fetchCases(): Promise<CaseRecord[]> {
  return request("/api/cases");
}

export function fetchCaseDetail(fir: string, p: Projection, k: number): Promise<CaseDetail> {
  const q = projectionQuery(p, k);
  q.set("fir", fir);
  return request(`/api/cases/detail?${q}`);
}

export function caseSourceUrl(fir: string): string {
  return `/api/cases/source?${new URLSearchParams({ fir })}`;
}

export function saveCase(body: {
  case: CaseRecord;
  original_fir?: string | null;
  create?: boolean;
  source_token?: string | null;
}): Promise<{ ok: boolean; fir: string; warning: string | null }> {
  return post("/api/cases", body);
}

export function fetchSourceTypes(): Promise<SourceType[]> {
  return request("/api/sources/types");
}

export function previewFile(sourceType: string, file: File): Promise<SourceRecord> {
  const q = new URLSearchParams({ source_type: sourceType, filename: file.name });
  return upload(`/api/sources/preview/file?${q}`, file);
}

export function previewText(sourceType: string, text: string): Promise<SourceRecord> {
  return post("/api/sources/preview/text", { source_type: sourceType, text });
}

export function commitSource(record: SourceRecord): Promise<{ entities: number; events: number }> {
  return post("/api/sources", { record });
}

// -- evidence and resolution ------------------------------------------------------

export function fetchEvidence(u: string, v: string): Promise<PairEvidence> {
  const q = new URLSearchParams({ u, v });
  return request<PairEvidence>(`/api/evidence?${q}`);
}

export function fetchLinkRows(p: Projection, k: number): Promise<LinkRow[]> {
  return request(withQuery("/api/evidence/links", projectionQuery(p, k)));
}

export function verifyLink(u: string, v: string, state: string): Promise<unknown> {
  return post("/api/links/verify", { u, v, state });
}

export function addLink(u: string, v: string, relation: string, unique = false): Promise<unknown> {
  return post("/api/links", { u, v, relation, unique });
}

export function fetchCandidates(): Promise<MergeCandidate[]> {
  return request("/api/resolution/candidates");
}

export function fetchResolved(): Promise<ResolvedIdentity[]> {
  return request("/api/resolution/resolved");
}

export function decideMerge(c: MergeCandidate, decision: "accepted" | "rejected"): Promise<unknown> {
  return post("/api/resolution/decide", { id_a: c.id_a, id_b: c.id_b, decision });
}

export function undoMerge(name: string): Promise<unknown> {
  return post("/api/resolution/undo", { name });
}

// -- analytics --------------------------------------------------------------------

function analytics<T>(path: string, p: Projection, k: number): Promise<T> {
  return request<T>(withQuery(`/api/analytics/${path}`, projectionQuery(p, k)));
}

export const fetchOverviewFacts = (p: Projection, k: number) => analytics<OverviewFacts>("overview", p, k);
export const fetchDisruption = (p: Projection, k: number) => analytics<Disruption>("disruption", p, k);
export const fetchDisruptionSummary = (p: Projection, k: number) =>
  analytics<{ text: string }>("disruption/summary", p, k);
export const fetchLeads = (p: Projection, k: number) => analytics<Lead[]>("leads", p, k);
export const fetchTimeline = (p: Projection, k: number) => analytics<Timeline>("timeline", p, k);
export const fetchMovement = (p: Projection, k: number) => analytics<Movement>("movement", p, k);
export const fetchPatterns = (p: Projection, k: number) => analytics<Patterns>("patterns", p, k);
export const fetchBridges = (p: Projection, k: number) => analytics<Bridge[]>("bridges", p, k);

export function fetchReport(p: Projection, k: number): Promise<Report> {
  return request(withQuery("/api/report", projectionQuery(p, k)));
}

// -- AI ---------------------------------------------------------------------------

export function fetchAiStatus(): Promise<AiStatus> {
  return request("/api/ai/status");
}

export function fetchProviders(): Promise<AiProvider[]> {
  return request("/api/ai/providers");
}

export interface AiForm {
  provider: string;
  model: string;
  api_key: string | null;
  base_url: string | null;
}

export function applyAiSettings(form: AiForm): Promise<AiStatus> {
  return post("/api/ai/settings", form);
}

export function testAi(form: AiForm): Promise<{ ok: boolean; message: string; status: AiStatus }> {
  return post("/api/ai/test", form);
}

export function forgetAiKey(): Promise<AiStatus> {
  return post("/api/ai/forget", {});
}

export function askCaseFile(question: string, p: Projection, k: number): Promise<{ answer: string }> {
  return post(withQuery("/api/ai/ask", projectionQuery(p, k)), { question });
}

export function briefOn(subject: string, p: Projection, k: number): Promise<{ briefing: string }> {
  return post(withQuery("/api/ai/brief", projectionQuery(p, k)), { subject });
}

export function adjudicate(c: MergeCandidate, p: Projection, k: number): Promise<{
  verdict: string; confidence: number; reasoning: string;
}> {
  return post(withQuery("/api/ai/adjudicate", projectionQuery(p, k)), { id_a: c.id_a, id_b: c.id_b });
}

export function extractCase(file: File): Promise<{ case: Partial<CaseRecord>; source_token: string }> {
  return upload(`/api/ai/extract?${new URLSearchParams({ filename: file.name })}`, file);
}
