import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "./client";

export type Me = {
  id: string;
  email: string;
  email_verified: boolean;
  display_name: string;
  deactivation_requested: boolean;
  created_at: string;
};

export const ME_QUERY_KEY = ["me"] as const;

export function useMe() {
  return useQuery({
    queryKey: ME_QUERY_KEY,
    queryFn: ({ signal }) => apiFetch<Me>("/me", { signal }),
  });
}

export function useUpdateDisplayName() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (displayName: string) =>
      apiFetch<Me>("/me", { method: "PATCH", body: { display_name: displayName } }),
    onSuccess: (me) => {
      queryClient.setQueryData(ME_QUERY_KEY, me);
    },
  });
}

export function useRequestDeactivation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<Me>("/me/deactivation-request", { method: "POST", body: {} }),
    onSuccess: (me) => {
      queryClient.setQueryData(ME_QUERY_KEY, me);
    },
  });
}
