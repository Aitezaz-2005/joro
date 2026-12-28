import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { orgPath } from "../org/paths";
import { ApiError } from "./errors";
import { apiFetch } from "./client";
import { organizationQueryKey } from "./organizations";

/** `RoleModel`. */
export type Role = {
  id: string;
  name: string;
  description: string;
  template_key: string | null;
  is_locked: boolean;
  permission_codes: string[];
  member_count: number;
  created_at: string;
  updated_at: string;
};

export type RoleCreateInput = {
  name: string;
  description: string;
  permission_codes: string[];
};

/** At least one field is required. */
export type RoleUpdateInput = Partial<RoleCreateInput>;

export function rolesQueryKey(organizationId: string) {
  return [...organizationQueryKey(organizationId), "roles"] as const;
}

/** Any operational member can list roles. */
export function useRoles(organizationId: string | undefined) {
  return useQuery({
    queryKey: rolesQueryKey(organizationId ?? ""),
    queryFn: ({ signal }) =>
      apiFetch<Role[]>(orgPath(organizationId as string, "roles"), { signal }),
    enabled: Boolean(organizationId),
  });
}

function invalidateRoles(queryClient: ReturnType<typeof useQueryClient>, organizationId: string) {
  void queryClient.invalidateQueries({ queryKey: rolesQueryKey(organizationId) });
  void queryClient.invalidateQueries({
    queryKey: [...organizationQueryKey(organizationId), "members"],
  });
}

/** Requires `roles.manage`. */
export function useCreateRole(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: RoleCreateInput) =>
      apiFetch<Role>(orgPath(organizationId, "roles"), { method: "POST", body: input }),
    onSuccess: () => invalidateRoles(queryClient, organizationId),
  });
}

export function useUpdateRole(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ roleId, ...input }: RoleUpdateInput & { roleId: string }) =>
      apiFetch<Role>(orgPath(organizationId, `roles/${encodeURIComponent(roleId)}`), {
        method: "PATCH",
        body: input,
      }),
    onSuccess: () => invalidateRoles(queryClient, organizationId),
  });
}

/** The server answers 204 with no body. `apiFetch` reports an empty body as `unexpected_response`, so a 204 is treated as success here. */
export function useDeleteRole(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (roleId: string): Promise<void> => {
      try {
        await apiFetch<unknown>(orgPath(organizationId, `roles/${encodeURIComponent(roleId)}`), {
          method: "DELETE",
        });
      } catch (error) {
        if (error instanceof ApiError && error.status === 204) return;
        throw error;
      }
    },
    onSuccess: () => invalidateRoles(queryClient, organizationId),
  });
}
