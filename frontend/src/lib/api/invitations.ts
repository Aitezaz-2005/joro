import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { orgPath } from "../org/paths";
import { apiFetch } from "./client";
import { MY_ORGANIZATIONS_QUERY_KEY, organizationQueryKey } from "./organizations";
import type { Page } from "./members";

export type InvitationStatus = "pending" | "accepted" | "revoked" | "expired";

/** `InvitationModel`. Never carries a token. */
export type Invitation = {
  id: string;
  email: string;
  status: InvitationStatus;
  role_ids: string[];
  expires_at: string;
  created_at: string;
  invited_by_display_name: string | null;
};

/**
 * `InvitationCreatedModel`. `token` and `accept_path` appear only in the creation response.
 * `delivery` is always "development_simulation": no email is sent.
 */
export type InvitationCreated = Invitation & {
  token: string;
  accept_path: string;
  delivery: "development_simulation";
};

export type InvitationCreateInput = { email: string; role_ids: string[] };

export type InvitationsParams = {
  status?: InvitationStatus;
  limit?: number;
  offset?: number;
};

export function invitationsQueryKey(organizationId: string, params: InvitationsParams = {}) {
  return [...organizationQueryKey(organizationId), "invitations", params] as const;
}

function queryString(params: InvitationsParams): string {
  const search = new URLSearchParams();
  if (params.status) search.set("status", params.status);
  if (params.limit !== undefined) search.set("limit", String(params.limit));
  if (params.offset !== undefined) search.set("offset", String(params.offset));
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** Requires `team.invite`. */
export function useInvitations(organizationId: string | undefined, params: InvitationsParams = {}) {
  return useQuery({
    queryKey: invitationsQueryKey(organizationId ?? "", params),
    queryFn: ({ signal }) =>
      apiFetch<Page<Invitation>>(
        `${orgPath(organizationId as string, "invitations")}${queryString(params)}`,
        { signal },
      ),
    enabled: Boolean(organizationId),
  });
}

/**
 * The creation response holds the one-time token. It is not written to the query cache:
 * the caller keeps it in component state and clears it when the dialog closes.
 */
export function useCreateInvitation(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: InvitationCreateInput) =>
      apiFetch<InvitationCreated>(orgPath(organizationId, "invitations"), {
        method: "POST",
        body: input,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: [...organizationQueryKey(organizationId), "invitations"],
      });
    },
  });
}

export function useRevokeInvitation(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (invitationId: string) =>
      apiFetch<Invitation>(
        orgPath(organizationId, `invitations/${encodeURIComponent(invitationId)}/revoke`),
        { method: "POST" },
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: [...organizationQueryKey(organizationId), "invitations"],
      });
    },
  });
}

/** The token travels in the request body only, never in a URL. */
export function useAcceptInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (token: string) =>
      apiFetch<{ organization_id: string }>("/invitations/accept", {
        method: "POST",
        body: { token },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: MY_ORGANIZATIONS_QUERY_KEY });
    },
  });
}
