import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { orgPath } from "../org/paths";
import type { DecisionInput } from "../org/schemas";
import type { OrganizationStatus } from "../org/transitions";
import {
  MY_ORGANIZATIONS_QUERY_KEY,
  organizationQueryKey,
  type Organization,
} from "./organizations";
import { apiFetch } from "./client";

/** `OrganizationAdminModel`: no `is_owner`, plus review fields. */
export type PlatformOrganization = Omit<Organization, "is_owner"> & {
  status_reason: string | null;
  created_by: string;
  decided_by: string | null;
  decided_at: string | null;
};

/** `GET /platform/organizations` returns a plain JSON array (see docs/API_PLAN.md). */
export type PlatformOrganizationList = PlatformOrganization[];

export type PlatformOrganizationsParams = {
  status?: OrganizationStatus;
  limit?: number;
  offset?: number;
};

export const PLATFORM_ORGANIZATIONS_KEY = ["organizations", "platform"] as const;

function queryString(params: PlatformOrganizationsParams): string {
  const search = new URLSearchParams();
  if (params.status) search.set("status", params.status);
  if (params.limit !== undefined) search.set("limit", String(params.limit));
  if (params.offset !== undefined) search.set("offset", String(params.offset));
  const text = search.toString();
  return text ? `?${text}` : "";
}

export function usePlatformOrganizations(params: PlatformOrganizationsParams = {}) {
  return useQuery({
    queryKey: [...PLATFORM_ORGANIZATIONS_KEY, params] as const,
    queryFn: ({ signal }) =>
      apiFetch<PlatformOrganizationList>(`/platform/organizations${queryString(params)}`, {
        signal,
      }),
  });
}

export function useDecideOrganization() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ organizationId, ...decision }: DecisionInput & { organizationId: string }) =>
      apiFetch<PlatformOrganization>(`/platform${orgPath(organizationId, "decision")}`, {
        method: "POST",
        body: decision,
      }),
    onSuccess: (_updated, { organizationId }) => {
      void queryClient.invalidateQueries({ queryKey: PLATFORM_ORGANIZATIONS_KEY });
      void queryClient.invalidateQueries({ queryKey: organizationQueryKey(organizationId) });
      void queryClient.invalidateQueries({ queryKey: MY_ORGANIZATIONS_QUERY_KEY });
    },
  });
}
