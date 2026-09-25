// Shapes returned by web/api. Kept by hand, and kept thin: the server owns
// every figure in here, the client only draws it.

import type { Tier } from "./generated/geometry";
import type { LayoutKind } from "./generated/layouts";

export interface GraphNode {
  name: string;
  node_type: string;
  attributes: Record<string, unknown>;
  /** Degree in the whole projection, even inside an ego view. */
  degree: number;
  /** Normalised layout space, y pointing UP (maths convention). */
  x: number;
  y: number;
  role: string | null;
  betweenness: number | null;
  eigenvector: number | null;
  covert_ratio: number | null;
  community: number | null;
  is_bridge: boolean;
  flags: string[];
  merged_names: string[];
  has_photo: boolean;
  /** Changes when the photo is replaced, so a cached image is not reused. */
  photo_version: number | null;
}

export interface GraphEdge {
  u: string;
  v: string;
  relation?: string;
  source?: string;
  confidence?: number;
  tier?: Tier;
  source_count?: number;
  event_count?: number;
  method?: string;
  verification?: string;
  common_neighbors?: string[];
}

export interface EgoInfo {
  root: string;
  depth: number;
  shown: number;
  total: number;
  hidden: number;
}

export interface GraphStats {
  nodes?: number;
  edges?: number;
  components?: number;
  largest_component?: number;
  fragmentation?: number;
}

export interface GraphPayload {
  layout: LayoutKind;
  nodes: GraphNode[];
  edges: GraphEdge[];
  stats: GraphStats;
  ego: EgoInfo | null;
  /** Set when the canvas shows the network as known at the end of a year. */
  year?: number | null;
}

export interface PathTrace {
  source: string;
  target: string;
  path: string[];
  hops: [string, string][];
  weakest: [string, string] | null;
  weakest_confidence: number | null;
  weakest_tier: string | null;
}

export interface Overview {
  data_version: number;
  stats: GraphStats;
  /** Evidenced links by tier, `casefile.tier_counts`. */
  tiers: { corroborated: number; single_source: number };
  counts: {
    cases: number;
    sources: number;
    entities: number;
    assertions: number;
    merge_candidates: number;
    accepted_merges: number;
  };
  firs: string[];
  case_filter_text: string;
  case_filter_label: string;
  case_filter_status: string;
  ai_status: string;
  run_log: { step: string; detail: string }[];
}

export type ProfileRow =
  | { kind: "section"; title: string }
  | { kind: "row"; label: string; value: string; mono: boolean };

export interface PersonDetails {
  roles: string[];
  firs: string[];
  source_files: string[];
  sections: string[];
  stations: string[];
  districts: string[];
  relation_notes: string[];
  address: string;
  phone: string;
  aliases: string;
  notes: string | null;
  degree: number;
  betweenness: number;
  eigenvector: number;
  community: number | null;
  is_bridge: boolean;
  risk: string;
}

export interface EntityRecord {
  id: string;
  canonical_name: string;
  entity_type: string;
  aliases: string[];
  identifiers: Record<string, string[]>;
  attributes: Record<string, unknown>;
  source_refs: string[];
}

export interface AssociateRow {
  name: string;
  relation: string;
  confidence: number;
  tier: string;
  sources: number;
  events: number;
  source: string;
  verification: string;
}

export interface EntityView {
  name: string;
  canonical_name: string;
  entity: EntityRecord | null;
  rows: ProfileRow[];
  details: PersonDetails;
  /** Direct links, strongest first, `associate_rows`. */
  associates: AssociateRow[];
}

export interface Assertion {
  subject: string;
  predicate: string;
  object: string;
  source_type: string;
  source_ref: string;
  method: string;
  method_label: string;
  confidence: number;
  effective_confidence: number;
  timestamp: string | null;
  locator: string;
  verification: string;
  is_hypothesis: boolean;
}

export interface PairEvidence {
  pair: [string, string];
  confidence: number;
  tier: string;
  sources: string[];
  assertions: Assertion[];
}

/**
 * What is shown, as opposed to what is known. The case filter's tri-state is
 * load-bearing: `null` is every case, a list is those cases, and an EMPTY list
 * is nothing at all, never "no filter".
 */
export interface Projection {
  minConfidence: number;
  cases: string[] | null;
  hypotheses: boolean;
}

export interface Explore {
  root: string;
  depth: number;
}

// -- the case file ------------------------------------------------------------

export interface CasePerson {
  name: string;
  relation: string;
  [key: string]: unknown;
}

export interface CaseRecord {
  fir_number: string;
  district: string;
  police_station: string;
  year: string;
  sections_of_law: string[];
  complainant: { name: string; address: string };
  accused: CasePerson[];
  victims: CasePerson[];
  source_document?: string;
  [key: string]: unknown;
}

export interface CaseDetail {
  case: CaseRecord;
  fields: { label: string; value: string; mono: boolean }[];
  people: {
    name: string;
    canonical_name: string;
    role: string;
    network_role: string;
    degree: number;
    other_firs: string;
  }[];
  has_source: boolean;
}

export interface EntityRow {
  name: string;
  role: string;
  source: string;
  canonical_name: string;
}

export interface NodeRow {
  name: string;
  node_type: string;
  role: string | null;
  degree: number;
  has_photo: boolean;
  photo_version: number | null;
}

export interface LinkRow {
  u: string;
  v: string;
  relation: string;
  confidence: number;
  tier: string;
  verification: string;
  status: string;
  sources: string;
  source_keys: string[];
  common_neighbors: string[];
}

export interface MergeCandidate {
  id_a: string;
  id_b: string;
  name_a: string;
  name_b: string;
  score: number;
  probability: number;
  strength: string;
  reasons: string[];
}

export interface ResolvedIdentity {
  name: string;
  merged_from: string[];
  identifiers: string;
}

export interface OverviewFacts {
  cards: { value: number; label: string }[];
  resolution: string;
  disruption: string;
  brokers: string;
  leads: string;
}

export interface Bridge {
  name: string;
  degree: number;
  betweenness: number;
}

/** `[text, bold]` runs: report lines never arrive as markup. */
export type ReportLine = [string, boolean][];

export interface Report {
  title: string;
  generated: string;
  sections: { title: string; lines: ReportLine[] }[];
  footer: string;
}

// -- analytics ----------------------------------------------------------------

export interface NetworkShape {
  components: number;
  largest_component: number;
  fragmentation: number;
  nodes?: number;
}

export interface Disruption {
  baseline?: GraphStats;
  steps?: {
    rank: number;
    node: string;
    components_after: number;
    largest_component_after: number;
    gain: number;
  }[];
  reach?: { rank: number; node: string; new_reach: number; coverage: number }[];
  set_effect?: { before: NetworkShape; after: NetworkShape } | null;
}

export interface Lead {
  u: string;
  v: string;
  common_neighbors: string[];
  common_count: number;
  adamic_adar: number;
  jaccard: number;
}

export interface Timeline {
  slices: { year: number; stats: GraphStats }[];
  growth: {
    year: number;
    nodes: number;
    edges: number;
    new_nodes: number;
    new_edges: number;
    components: number;
  }[];
  succession: { year: number; departed: string; successor: string; summary: string }[];
}

export interface Ping {
  entity: string;
  time: string;
  tower_id: string | null;
  lat: number;
  lon: number;
  source_file: string;
}

export interface Encounter {
  a: string;
  b: string;
  time_a: string;
  time_b: string;
  tower_id: string | null;
  distance_km: number;
  gap_minutes: number;
  [key: string]: unknown;
}

export interface Movement {
  pings: Ping[];
  colocations: Encounter[];
  notable: Encounter[];
}

export interface Recommendation {
  priority: string;
  title: string;
  justification: string;
  action: string;
  entity?: string | null;
  score?: number;
}

export interface Patterns {
  frequency_spikes: {
    pair: [string, string];
    date: string;
    count: number;
    baseline_mean: number;
    z_score: number;
    source_file?: string;
  }[];
  financial_outliers: {
    from: string | null;
    to: string | null;
    amount: number;
    date: string | null;
    reason: string;
    bound?: number;
    source_file?: string;
  }[];
  recommendations: Recommendation[];
}

// -- the dossier --------------------------------------------------------------

export interface DossierRow {
  other: string;
  outgoing: boolean;
  timestamp: string;
  relation: string;
  source_file: string;
  attributes: Record<string, unknown>;
  duration_sec?: string | number | null;
  tower_id?: string | null;
  amount?: string | number | null;
  transaction_type?: string | null;
}

export interface Dossier {
  subject: string;
  entity: EntityRecord | null;
  details: PersonDetails;
  role: {
    role?: string;
    role_description?: string;
    covert_ratio?: number | null;
    flags?: string[];
  };
  calls: DossierRow[];
  contacts: Record<string, { calls: number; seconds: number; first: string | null; last: string | null }>;
  transactions: DossierRow[];
  counterparties: Record<string, { count: number; total: number; sent: number; received: number }>;
  colocations: (Encounter & { other: string })[];
  notable_pairs: [string, string][];
  assertions: Assertion[];
  spikes: Patterns["frequency_spikes"];
  outliers: Patterns["financial_outliers"];
  associates: {
    name: string;
    relation: string;
    confidence: number;
    tier: string;
    sources: number;
    events: number;
    source: string;
    verification: string;
  }[];
  evidence: {
    other: string;
    predicate: string;
    source_ref: string;
    source_type: string;
    method: string;
    method_label: string;
    confidence: number;
    count: number;
    first: string | null;
    last: string | null;
    locators: string[];
    verification: string;
  }[];
}

// -- sources and AI -----------------------------------------------------------

export interface SourceType {
  key: string;
  label: string;
  kind: "file" | "text";
}

export interface SourceRecord {
  source_type: string;
  source_file: string;
  entities: { name: string; type: string; attributes: Record<string, unknown> }[];
  events: unknown[];
}

export interface AiStatus {
  provider: string;
  label: string;
  model: string;
  base_url: string;
  configured: boolean;
  key_source: string | null;
  env_var: string;
  env_present: boolean;
  supports_pdf: boolean;
  supports_images: boolean;
  status_text: string;
}

export interface AiProvider {
  key: string;
  label: string;
  models: string[];
  default_model: string;
  base_url: string;
  notes: string;
  key_url: string;
  supports_pdf: boolean;
  supports_images: boolean;
  env_var: string;
  env_present: boolean;
  env_name: string | null;
}
