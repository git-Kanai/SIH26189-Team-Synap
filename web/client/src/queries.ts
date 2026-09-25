// Server state, one hook per question.
//
// Every key starts with the question and carries the projection it was asked
// at, so moving a lens refetches exactly what depends on it. A mutation
// invalidates everything, the web's `_sync_after_mutation()`.

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import * as api from "./api";
import { useApp } from "./state/store";
import type { Projection } from "./types";

function useLens(): [Projection, number] {
  return [useApp((s) => s.projection), useApp((s) => s.k)];
}

export function useOverview() {
  const [p, k] = useLens();
  return useQuery({
    queryKey: ["overview", p, k],
    queryFn: () => api.fetchOverview(p, k),
    placeholderData: keepPreviousData,
  });
}

export function useNodes() {
  const [p, k] = useLens();
  return useQuery({
    queryKey: ["nodes", p, k],
    queryFn: () => api.fetchNodes(p, k),
    placeholderData: keepPreviousData,
  });
}

export function useEntities() {
  return useQuery({ queryKey: ["entities"], queryFn: api.fetchEntities });
}

export function useCases() {
  return useQuery({ queryKey: ["cases"], queryFn: api.fetchCases });
}

export function useCaseDetail(fir: string | null) {
  const [p, k] = useLens();
  return useQuery({
    queryKey: ["case", fir, p, k],
    queryFn: () => api.fetchCaseDetail(fir!, p, k),
    enabled: fir !== null,
    placeholderData: keepPreviousData,
  });
}

export function useEntity(name: string | null) {
  const [p, k] = useLens();
  return useQuery({
    queryKey: ["entity", name, p, k],
    queryFn: () => api.fetchEntity(name!, p, k),
    enabled: name !== null,
    retry: false,
  });
}

export function useDossier(name: string) {
  const [p, k] = useLens();
  return useQuery({
    queryKey: ["dossier", name, p, k],
    queryFn: () => api.fetchDossier(name, p, k),
    retry: false,
  });
}

function lensQuery<T>(name: string, fn: (p: Projection, k: number) => Promise<T>) {
  return function useLensQuery() {
    const [p, k] = useLens();
    return useQuery({
      queryKey: [name, p, k],
      queryFn: () => fn(p, k),
      placeholderData: keepPreviousData,
    });
  };
}

export const useOverviewFacts = lensQuery("overview-facts", api.fetchOverviewFacts);
export const useDisruption = lensQuery("disruption", api.fetchDisruption);
export const useDisruptionSummary = lensQuery("disruption-summary", api.fetchDisruptionSummary);
export const useLeads = lensQuery("leads", api.fetchLeads);
export const useTimeline = lensQuery("timeline", api.fetchTimeline);
export const useMovement = lensQuery("movement", api.fetchMovement);
export const usePatterns = lensQuery("patterns", api.fetchPatterns);
export const useBridges = lensQuery("bridges", api.fetchBridges);
export const useLinkRows = lensQuery("links", api.fetchLinkRows);
export const useReport = lensQuery("report", api.fetchReport);

export function useCandidates() {
  return useQuery({ queryKey: ["candidates"], queryFn: api.fetchCandidates });
}

export function useResolved() {
  return useQuery({ queryKey: ["resolved"], queryFn: api.fetchResolved });
}

export function usePairEvidence(u: string | null, v: string | null) {
  return useQuery({
    queryKey: ["evidence", u, v],
    queryFn: () => api.fetchEvidence(u!, v!),
    enabled: u !== null && v !== null,
    retry: false,
  });
}

export function useAiStatus() {
  return useQuery({ queryKey: ["ai-status"], queryFn: api.fetchAiStatus });
}

export function useProviders() {
  return useQuery({ queryKey: ["ai-providers"], queryFn: api.fetchProviders });
}

export function useSourceTypes() {
  return useQuery({ queryKey: ["source-types"], queryFn: api.fetchSourceTypes });
}
