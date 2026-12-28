import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { orgPath } from "../org/paths";
import { apiFetch } from "./client";
import { ApiError } from "./errors";
import { organizationQueryKey } from "./organizations";

/** `PermissionModel`. */
export type Permission = {
  code: string;
  description: string;
  area: string;
  is_enforced: boolean;
};

/** `AccessModel`: the caller's own permissions in one organization. */
export type Access = {
  membership_id: string;
  is_owner: boolean;
  permissions: string[];
};

export const PERMISSIONS_QUERY_KEY = ["permissions"] as const;

export function accessQueryKey(organizationId: string) {
  return [...organizationQueryKey(organizationId), "access"] as const;
}

/** The fixed permission catalog. It never changes at runtime, so it is cached for a long time. */
export function usePermissionCatalog() {
  return useQuery({
    queryKey: PERMISSIONS_QUERY_KEY,
    queryFn: ({ signal }) => apiFetch<Permission[]>("/permissions", { signal }),
    staleTime: 5 * 60_000,
  });
}

/**
 * Refetches the access query once for each 403 `forbidden` returned by any other query or
 * mutation, so a revoked permission removes navigation items without a reload. The access
 * query's own errors are ignored, so this cannot loop.
 */
export function useRefetchAccessOnForbidden(organizationId: string | undefined) {
  const queryClient = useQueryClient();
  useEffect(() => {
    if (!organizationId) return;
    const key = accessQueryKey(organizationId);
    const isForbidden = (error: unknown) =>
      error instanceof ApiError && error.status === 403 && error.code === "forbidden";
    const refetch = () => void queryClient.refetchQueries({ queryKey: key, exact: true });
    const unsubscribeQueries = queryClient.getQueryCache().subscribe((event) => {
      if (event.type !== "updated" || event.action.type !== "error") return;
      if (event.query.queryKey.join("/") === key.join("/")) return;
      if (isForbidden(event.action.error)) refetch();
    });
    const unsubscribeMutations = queryClient.getMutationCache().subscribe((event) => {
      if (event.type !== "updated" || event.action.type !== "error") return;
      if (isForbidden(event.action.error)) refetch();
    });
    return () => {
      unsubscribeQueries();
      unsubscribeMutations();
    };
  }, [queryClient, organizationId]);
}

/** The caller's permissions come from the server on every load. Hiding a link is not authorization. */
export function useMyAccess(organizationId: string | undefined) {
  return useQuery({
    queryKey: accessQueryKey(organizationId ?? ""),
    queryFn: ({ signal }) =>
      apiFetch<Access>(orgPath(organizationId as string, "me/permissions"), { signal }),
    enabled: Boolean(organizationId),
  });
}
