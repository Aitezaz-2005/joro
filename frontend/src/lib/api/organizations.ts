import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { orgPath } from "../org/paths";
import type { OrganizationApplication, SettingsInput } from "../org/schemas";
import type { OrganizationStatus } from "../org/transitions";
import { apiFetch } from "./client";

export type OrganizationSummary = {
  id: string;
  slug: string;
  name: string;
  status: OrganizationStatus;
  is_owner: boolean;
};

export type MyOrganizations = {
  items: OrganizationSummary[];
  is_platform_admin: boolean;
};

export type OrganizationCategory = {
  id: string;
  code: string;
  label: string;
};

/** `OrganizationModel`; `status_reason` is present for the owner model only. */
export type Organization = {
  id: string;
  slug: string;
  name: string;
  description: string;
  category_code: string;
  category_label: string;
  logo_path: string | null;
  currency: string;
  status: OrganizationStatus;
  is_owner: boolean;
  created_at: string;
  updated_at: string;
  status_reason?: string | null;
};

export const MY_ORGANIZATIONS_QUERY_KEY = ["organizations", "mine"] as const;
export const CATEGORIES_QUERY_KEY = ["organizations", "categories"] as const;

/** Every organization-scoped key starts with ["organizations", organizationId]. */
export function organizationQueryKey(organizationId: string) {
  return ["organizations", organizationId] as const;
}

export function useMyOrganizations() {
  return useQuery({
    queryKey: MY_ORGANIZATIONS_QUERY_KEY,
    queryFn: ({ signal }) => apiFetch<MyOrganizations>("/me/organizations", { signal }),
  });
}

export function useCategories() {
  return useQuery({
    queryKey: CATEGORIES_QUERY_KEY,
    queryFn: ({ signal }) =>
      apiFetch<OrganizationCategory[]>("/organization-categories", { signal }),
    staleTime: 5 * 60_000,
  });
}

export function useOrganization(organizationId: string | undefined) {
  return useQuery({
    queryKey: organizationQueryKey(organizationId ?? ""),
    queryFn: ({ signal }) => apiFetch<Organization>(orgPath(organizationId as string), { signal }),
    enabled: Boolean(organizationId),
  });
}

export function useCreateOrganization() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: OrganizationApplication) =>
      apiFetch<Organization>("/organizations", { method: "POST", body: input }),
    onSuccess: (organization) => {
      queryClient.setQueryData(organizationQueryKey(organization.id), organization);
      void queryClient.invalidateQueries({ queryKey: MY_ORGANIZATIONS_QUERY_KEY });
    },
  });
}

export function useUpdateOrganization(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: SettingsInput) =>
      apiFetch<Organization>(orgPath(organizationId), { method: "PATCH", body: input }),
    onSuccess: (organization) => {
      queryClient.setQueryData(organizationQueryKey(organizationId), organization);
      void queryClient.invalidateQueries({ queryKey: MY_ORGANIZATIONS_QUERY_KEY });
    },
  });
}
