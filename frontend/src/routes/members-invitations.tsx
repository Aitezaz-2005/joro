import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { ConfirmDialog, CopyOnceField, FilterChips, PermissionGate } from "@/components/rbac";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import {
  useCreateInvitation,
  useInvitations,
  useRevokeInvitation,
  type Invitation,
  type InvitationStatus,
} from "@/lib/api/invitations";
import { useMyAccess } from "@/lib/api/permissions";
import { useRoles, type Role } from "@/lib/api/roles";
import {
  GENERIC_ERROR_MESSAGE,
  INVITE_EMAIL_MAX,
  MAX_ROLES_PER_INVITATION,
  invitationFormSchema,
  rbacErrorMessage,
  type InvitationFormInput,
  type InvitationFormValues,
} from "@/lib/rbac/schemas";

const PAGE_SIZE = 20;

type StatusFilter = "all" | InvitationStatus;

const STATUS_OPTIONS: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "accepted", label: "Accepted" },
  { value: "revoked", label: "Revoked" },
  { value: "expired", label: "Expired" },
];

const STATUS_LABELS: Record<InvitationStatus, string> = {
  pending: "Pending",
  accepted: "Accepted",
  revoked: "Revoked",
  expired: "Expired",
};

function errorText(error: unknown): string {
  return error instanceof ApiError ? rbacErrorMessage(error.code) : GENERIC_ERROR_MESSAGE;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString();
}

/** The link lives in this component state only and is cleared when the dialog closes. */
type IssuedLink = { link: string; email: string };

function InvitationForm({
  organizationId,
  roles,
  heldCodes,
  isOwner,
  onCreated,
}: {
  organizationId: string;
  roles: Role[];
  heldCodes: ReadonlySet<string>;
  isOwner: boolean;
  onCreated: (issued: IssuedLink) => void;
}) {
  const create = useCreateInvitation(organizationId);
  const [serverError, setServerError] = useState<string | null>(null);
  const form = useForm<InvitationFormInput, unknown, InvitationFormValues>({
    resolver: zodResolver(invitationFormSchema),
    defaultValues: { email: "", role_ids: [] },
  });
  const selected = useWatch({ control: form.control, name: "role_ids" });

  function toggle(roleId: string, checked: boolean) {
    const next = checked ? [...selected, roleId] : selected.filter((id) => id !== roleId);
    form.setValue("role_ids", next, { shouldValidate: true, shouldDirty: true });
  }

  async function onSubmit(values: InvitationFormValues) {
    setServerError(null);
    try {
      const created = await create.mutateAsync(values);
      onCreated({
        link: `${window.location.origin}${created.accept_path}`,
        email: created.email,
      });
      // Drop the token from the mutation observer as soon as it is handed over.
      create.reset();
      form.reset({ email: "", role_ids: [] });
    } catch (error) {
      // Input is kept so the user can correct and retry.
      setServerError(errorText(error));
    }
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="grid gap-4">
        <FormField
          control={form.control}
          name="email"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Email address</FormLabel>
              <FormControl>
                <Input {...field} type="email" autoComplete="off" maxLength={INVITE_EMAIL_MAX} />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <fieldset className="grid gap-2">
          <legend className="text-label-lg text-on-surface">
            Roles (optional, up to {MAX_ROLES_PER_INVITATION})
          </legend>
          {roles.length === 0 ? (
            <p className="text-body-md text-on-surface-variant">No roles are available.</p>
          ) : (
            <ul className="grid gap-1">
              {roles.map((role) => {
                const checked = selected.includes(role.id);
                const lacksCodes =
                  !isOwner && role.permission_codes.some((code) => !heldCodes.has(code));
                const disabled =
                  role.is_locked ||
                  lacksCodes ||
                  (!checked && selected.length >= MAX_ROLES_PER_INVITATION);
                const inputId = `invite-role-${role.id}`;
                return (
                  <li key={role.id} className="flex min-h-10 items-center gap-3">
                    <input
                      id={inputId}
                      type="checkbox"
                      className="size-5 shrink-0 accent-primary"
                      checked={checked}
                      disabled={disabled}
                      onChange={(event) => toggle(role.id, event.target.checked)}
                    />
                    <label htmlFor={inputId} className="min-w-0 break-words text-body-md">
                      {role.name}
                      {role.is_locked ? (
                        <span className="text-on-surface-variant"> (cannot be invited)</span>
                      ) : lacksCodes ? (
                        <span className="text-on-surface-variant">
                          {" "}
                          (includes permissions you do not hold)
                        </span>
                      ) : null}
                    </label>
                  </li>
                );
              })}
            </ul>
          )}
          {form.formState.errors.role_ids?.message ? (
            <p role="alert" className="text-body-md text-error">
              {form.formState.errors.role_ids.message}
            </p>
          ) : null}
        </fieldset>
        {serverError ? (
          <p role="alert" className="text-body-md text-error">
            {serverError}
          </p>
        ) : null}
        <Button type="submit" disabled={create.isPending} className="w-full sm:w-auto">
          {create.isPending ? "Creating..." : "Create invitation"}
        </Button>
      </form>
    </Form>
  );
}

function InvitationItem({
  invitation,
  roleNames,
  onRevoke,
}: {
  invitation: Invitation;
  roleNames: Map<string, string>;
  onRevoke: (invitation: Invitation) => void;
}) {
  const names = invitation.role_ids.map((id) => roleNames.get(id)).filter(Boolean) as string[];
  return (
    <li className="grid gap-2 border-b border-outline-variant py-3 last:border-b-0 md:grid-cols-[minmax(0,1fr)_auto] md:items-center md:gap-4">
      <div className="grid min-w-0 gap-1">
        <p className="break-words text-body-md text-on-surface">{invitation.email}</p>
        <p className="break-words text-body-md text-on-surface-variant">
          <span className="text-label-lg text-on-surface">{STATUS_LABELS[invitation.status]}</span>
          {" · "}
          {invitation.status === "pending" ? "Expires" : "Expired or closed"}{" "}
          {formatDate(invitation.expires_at)}
          {invitation.invited_by_display_name
            ? ` · Invited by ${invitation.invited_by_display_name}`
            : ""}
        </p>
        <p className="break-words text-body-md text-on-surface-variant">
          Roles: {names.length > 0 ? names.join(", ") : "None"}
        </p>
      </div>
      {invitation.status === "pending" ? (
        <Button
          type="button"
          variant="outline"
          className="min-h-10 min-w-10 w-full md:w-auto"
          onClick={() => onRevoke(invitation)}
        >
          Revoke
          <span className="sr-only"> invitation for {invitation.email}</span>
        </Button>
      ) : null}
    </li>
  );
}

function InvitationsContent({
  organizationId,
  heldCodes,
  isOwner,
}: {
  organizationId: string;
  heldCodes: ReadonlySet<string>;
  isOwner: boolean;
}) {
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [offset, setOffset] = useState(0);
  const [showForm, setShowForm] = useState(false);
  const [issued, setIssued] = useState<IssuedLink | null>(null);
  const [toRevoke, setToRevoke] = useState<Invitation | null>(null);
  const [revokeError, setRevokeError] = useState<string | null>(null);

  const list = useInvitations(organizationId, {
    status: filter === "all" ? undefined : filter,
    limit: PAGE_SIZE,
    offset,
  });
  const rolesQuery = useRoles(organizationId);
  const revoke = useRevokeInvitation(organizationId);

  const roles = rolesQuery.data ?? [];
  const roleNames = new Map(roles.map((role) => [role.id, role.name]));

  async function confirmRevoke() {
    if (!toRevoke) return;
    setRevokeError(null);
    try {
      await revoke.mutateAsync(toRevoke.id);
      setToRevoke(null);
    } catch (error) {
      setRevokeError(errorText(error));
    }
  }

  function closeLinkDialog() {
    setIssued(null);
  }

  let body;
  if (list.isPending) {
    body = <LoadingState label="Loading invitations…" />;
  } else if (list.isError) {
    body =
      list.error instanceof ApiError && list.error.status === 403 ? (
        <PermissionDeniedState testId="invitations-denied" />
      ) : (
        <ErrorState
          testId="invitations-error"
          title="Could not load invitations"
          onRetry={() => void list.refetch()}
        />
      );
  } else if (list.data.items.length === 0) {
    body =
      filter === "all" ? (
        <EmptyState
          testId="invitations-empty"
          title="No invitations yet."
          action={
            <Button type="button" onClick={() => setShowForm(true)}>
              Invite member
            </Button>
          }
        />
      ) : (
        <EmptyState
          testId="invitations-empty"
          title="No invitations match this filter."
          action={
            <Button type="button" variant="outline" onClick={() => setFilter("all")}>
              Clear filter
            </Button>
          }
        />
      );
  } else {
    const { items, total } = list.data;
    const from = offset + 1;
    const to = offset + items.length;
    const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    const page = Math.floor(offset / PAGE_SIZE) + 1;
    body = (
      <div className="grid gap-3">
        <ul aria-label="Invitations">
          {items.map((invitation) => (
            <InvitationItem
              key={invitation.id}
              invitation={invitation}
              roleNames={roleNames}
              onRevoke={(value) => {
                setRevokeError(null);
                setToRevoke(value);
              }}
            />
          ))}
        </ul>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-body-md text-on-surface-variant">
            Showing {from} to {to} of {total} · Page {page} of {pages}
          </p>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={offset + PAGE_SIZE >= total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="invitations-heading"
        title="Invitations"
        description="Invite people by email. Links are shown once and no email is sent."
        actions={
          <Button type="button" onClick={() => setShowForm((value) => !value)}>
            {showForm ? "Close form" : "Invite member"}
          </Button>
        }
      />

      {showForm ? (
        <Card>
          <CardHeader>
            <CardTitle>Invite a member</CardTitle>
            <CardDescription>
              The invitation is valid for 7 days and works only for a verified account with this
              email address.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {rolesQuery.isPending ? (
              <LoadingState label="Loading roles…" />
            ) : rolesQuery.isError ? (
              <ErrorState title="Could not load roles" onRetry={() => void rolesQuery.refetch()} />
            ) : (
              <InvitationForm
                organizationId={organizationId}
                roles={roles}
                heldCodes={heldCodes}
                isOwner={isOwner}
                onCreated={setIssued}
              />
            )}
          </CardContent>
        </Card>
      ) : null}

      <FilterChips
        label="Filter by status"
        options={STATUS_OPTIONS}
        value={filter}
        onChange={(value) => {
          setFilter(value);
          setOffset(0);
        }}
      />

      {body}

      <ConfirmDialog
        open={toRevoke !== null}
        onOpenChange={(open) => {
          if (!open) setToRevoke(null);
        }}
        title="Revoke invitation?"
        consequence={
          <>
            The invitation for {toRevoke?.email} can no longer be accepted.
            {revokeError ? (
              <span role="alert" className="mt-2 block text-error">
                {revokeError}
              </span>
            ) : null}
          </>
        }
        confirmLabel={revoke.isPending ? "Revoking..." : "Revoke invitation"}
        pending={revoke.isPending}
        onConfirm={() => void confirmRevoke()}
      />

      <AlertDialog
        open={issued !== null}
        onOpenChange={(open) => {
          if (!open) closeLinkDialog();
        }}
      >
        <AlertDialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
          <AlertDialogHeader>
            <AlertDialogTitle>Invitation created</AlertDialogTitle>
            <AlertDialogDescription>
              Send this link to {issued?.email}. It is shown only now.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {issued ? <CopyOnceField link={issued.link} /> : null}
          <AlertDialogFooter>
            <AlertDialogCancel>Close</AlertDialogCancel>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

export function MembersInvitationsRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const access = useMyAccess(organizationId);

  if (!organizationId) {
    return <ErrorState title="Could not load invitations" />;
  }

  const held = new Set(access.data?.permissions ?? []);
  const isOwner = access.data?.is_owner ?? false;
  return (
    <PermissionGate
      allowed={isOwner || held.has("team.invite")}
      isLoading={access.isPending}
      isError={access.isError}
      onRetry={() => void access.refetch()}
    >
      <InvitationsContent organizationId={organizationId} heldCodes={held} isOwner={isOwner} />
    </PermissionGate>
  );
}
