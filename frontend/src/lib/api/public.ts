import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "./client";

/** `PublicOrganization`: exactly the public fields. */
export type PublicOrganization = {
  slug: string;
  name: string;
  description: string;
  category_code: string;
  category_label: string;
  logo_path: string | null;
};

export type PublicOrganizationsParams = { limit?: number; offset?: number };

export function publicOrganizationsQueryKey(params: PublicOrganizationsParams = {}) {
  return ["public", "organizations", params] as const;
}

function queryString(params: PublicOrganizationsParams): string {
  const search = new URLSearchParams();
  if (params.limit !== undefined) search.set("limit", String(params.limit));
  if (params.offset !== undefined) search.set("offset", String(params.offset));
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** One public organization by slug. A missing or hidden organization answers 404. */
export function usePublicOrganization(slug: string | undefined) {
  return useQuery({
    queryKey: ["public", "organization", slug ?? ""] as const,
    queryFn: ({ signal }) =>
      apiFetch<PublicOrganization>(`/public/organizations/${encodeURIComponent(slug as string)}`, {
        signal,
      }),
    enabled: Boolean(slug),
    retry: false,
  });
}

/** Open organizations for the join screen. Returns a plain JSON array. */
export function usePublicOrganizations(params: PublicOrganizationsParams = {}) {
  return useQuery({
    queryKey: publicOrganizationsQueryKey(params),
    queryFn: ({ signal }) =>
      apiFetch<PublicOrganization[]>(`/public/organizations${queryString(params)}`, { signal }),
  });
}
