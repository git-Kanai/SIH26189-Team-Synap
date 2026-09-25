import { QueryClient } from "@tanstack/react-query";

// The case file changes only through this app's own mutations, which
// invalidate what they touch. Refetching because a window regained focus would
// only refit a canvas the analyst had arranged.
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: false, staleTime: Infinity, retry: 1 },
  },
});
