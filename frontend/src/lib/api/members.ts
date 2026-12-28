import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { orgPath } from "../org/paths";
import { apiFetch } from "./client";
import { MY_ORGANIZATIONS_QUERY_KEY, organizationQueryKey } from "./organizations";

export type Page<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
};

export type MembershipStatus = "pending" | "active" | "rejected" | "left" | "removed" | "suspended";

export type MembershipDecisionAction = "approve" | "reject" | "suspend" | "reinstate" | "remove";

export type MembershipRoleRef = { id: string; name: string };

/** `MembershipModel`. `email` is null for callers without `members.view`. */
export type Membership = {
  id: string;
  user_id: string;
  display_name: string;
  email: string | null;
  status: MembershipStatus;
  is_owner: boolean;
  roles: MembershipRoleRef[];
  requested_at: string | null;
  joined_at: string | null;
  status_changed_at: string | null;
};

/** `DirectoryEntry`: display name only. */
export type DirectoryEntry = { display_name: string };

/** `ApplicationModel`. */
export type Application = {
  id: string;
  organization_slug: string;
  organization_name: string;
  status: MembershipStatus;
  requested_at: string | null;
  decided_at: string | null;
};

export type MembersParams = {
  status?: MembershipStatus;
  core_team?: boolean;
  limit?: number;
  offset?: number;
};

export type PageParams = { limit?: number; offset?: number };

export const MY_APPLICATIONS_QUERY_KEY = ["me", "membership-applications"] as const;

export function membersQueryKey(organizationId: string, params: MembersParams = {}) {
  return [...organizationQueryKey(organizationId), "members", params] as const;
}

export function directoryQueryKey(organizationId: string, params: PageParams = {}) {
  return [...organizationQueryKey(organizationId), "directory", params] as const;
}

function queryString(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** Requires `members.view`. */
export function useMembers(organizationId: string | undefined, params: MembersParams = {}) {
  return useQuery({
    queryKey: membersQueryKey(organizationId ?? "", params),
    queryFn: ({ signal }) =>
      apiFetch<Page<Membership>>(
        `${orgPath(organizationId as string, "memberships")}${queryString(params)}`,
        { signal },
      ),
    enabled: Boolean(organizationId),
  });
}

/** Any operational member can read the display-name directory. */
export function useDirectory(organizationId: string | undefined, params: PageParams = {}) {
  return useQuery({
    queryKey: directoryQueryKey(organizationId ?? "", params),
    queryFn: ({ signal }) =>
      apiFetch<Page<DirectoryEntry>>(
        `${orgPath(organizationId as string, "directory")}${queryString(params)}`,
        { signal },
      ),
    enabled: Boolean(organizationId),
  });
}

export function useMyApplications() {
  return useQuery({
    queryKey: MY_APPLICATIONS_QUERY_KEY,
    queryFn: ({ signal }) => apiFetch<Application[]>("/me/membership-applications", { signal }),
  });
}

/** The body carries the organization slug only. Nothing else is accepted. */
export function useApplyForMembership() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (slug: string) =>
      apiFetch<Application>("/membership-applications", { method: "POST", body: { slug } }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: MY_APPLICATIONS_QUERY_KEY });
      void queryClient.invalidateQueries({ queryKey: MY_ORGANIZATIONS_QUERY_KEY });
    },
  });
}

function invalidateMembers(queryClient: ReturnType<typeof useQueryClient>, organizationId: string) {
  void queryClient.invalidateQueries({
    queryKey: [...organizationQueryKey(organizationId), "members"],
  });
  void queryClient.invalidateQueries({
    queryKey: [...organizationQueryKey(organizationId), "directory"],
  });
  void queryClient.invalidateQueries({
    queryKey: [...organizationQueryKey(organizationId), "roles"],
  });
}

/** Requires `members.manage`. */
export function useDecideMembership(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      membershipId,
      decision,
    }: {
      membershipId: string;
      decision: MembershipDecisionAction;
    }) =>
      apiFetch<Membership>(
        orgPath(organizationId, `memberships/${encodeURIComponent(membershipId)}/decision`),
        {
          method: "POST",
          body: { decision },
        },
      ),
    onSuccess: () => invalidateMembers(queryClient, organizationId),
  });
}

export function useLeaveOrganization(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<{ membership_id: string | null; status: "left" }>(
        orgPath(organizationId, "memberships/me/leave"),
        { method: "POST" },
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: MY_ORGANIZATIONS_QUERY_KEY });
      invalidateMembers(queryClient, organizationId);
    },
  });
}

/** Replaces the member's role set. Requires `roles.manage`. */
export function useReplaceMembershipRoles(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ membershipId, roleIds }: { membershipId: string; roleIds: string[] }) =>
      apiFetch<Membership>(
        orgPath(organizationId, `memberships/${encodeURIComponent(membershipId)}/roles`),
        {
          method: "PUT",
          body: { role_ids: roleIds },
        },
      ),
    onSuccess: () => invalidateMembers(queryClient, organizationId),
  });
}
