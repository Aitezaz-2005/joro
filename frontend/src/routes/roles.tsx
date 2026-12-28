import { useState, type FormEvent } from "react";
import { useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import { ConfirmDialog, PermissionChecklist, PermissionGate } from "@/components/rbac";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/errors";
import { useMembers, useReplaceMembershipRoles, type Membership } from "@/lib/api/members";
import { useMyAccess, usePermissionCatalog, type Permission } from "@/lib/api/permissions";
import {
  useCreateRole,
  useDeleteRole,
  useRoles,
  useUpdateRole,
  type Role,
} from "@/lib/api/roles";
import {
  ROLE_DESCRIPTION_MAX,
  ROLE_NAME_MAX,
  createRoleFormSchema,
  rbacErrorMessage,
} from "@/lib/rbac/schemas";

function errorText(error: unknown): string {
  return rbacErrorMessage(error instanceof ApiError ? error.code : null);
}

function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

type RoleDraft = { name: string; description: string; permission_codes: string[] };

/** Create or edit form. The input is kept when the server rejects the request. */
function RoleForm({
  organizationId,
  role,
  catalog,
  callerCodes,
  onDone,
}: {
  organizationId: string;
  /** Present when editing. */
  role?: Role;
  catalog: readonly Permission[];
  callerCodes: ReadonlySet<string>;
  onDone: () => void;
}) {
  const create = useCreateRole(organizationId);
  const update = useUpdateRole(organizationId);
  const [draft, setDraft] = useState<RoleDraft>({
    name: role?.name ?? "",
    description: role?.description ?? "",
    permission_codes: role?.permission_codes ?? [],
  });
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const pending = create.isPending || update.isPending;
  const nameId = `role-name-${role?.id ?? "new"}`;
  const descId = `role-description-${role?.id ?? "new"}`;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    setServerError(null);
    const parsed = createRoleFormSchema(catalog.map((p) => p.code)).safeParse(draft);
    if (!parsed.success) {
      setFieldError(parsed.error.issues[0]?.message ?? "Check the form and try again.");
      return;
    }
    setFieldError(null);
    try {
      if (role) {
        await update.mutateAsync({ roleId: role.id, ...parsed.data });
      } else {
        await create.mutateAsync(parsed.data);
      }
      onDone();
    } catch (error) {
      setServerError(errorText(error));
    }
  }

  return (
    <form
      onSubmit={(event) => void onSubmit(event)}
      noValidate
      aria-label={role ? `Edit role ${role.name}` : "Create role"}
      className="grid gap-4"
    >
      <div className="grid gap-2">
        <Label htmlFor={nameId}>Name</Label>
        <Input
          id={nameId}
          type="text"
          value={draft.name}
          maxLength={ROLE_NAME_MAX}
          onChange={(event) => setDraft({ ...draft, name: event.target.value })}
        />
      </div>
      <div className="grid gap-2">
        <Label htmlFor={descId}>Description</Label>
        <Textarea
          id={descId}
          rows={3}
          value={draft.description}
          maxLength={ROLE_DESCRIPTION_MAX}
          onChange={(event) => setDraft({ ...draft, description: event.target.value })}
        />
      </div>
      <PermissionChecklist
        permissions={catalog}
        selected={draft.permission_codes}
        callerCodes={callerCodes}
        disabled={pending}
        onChange={(codes) => setDraft({ ...draft, permission_codes: codes })}
      />
      {fieldError ? (
        <p role="alert" className="text-body-md text-error">
          {fieldError}
        </p>
      ) : null}
      {serverError ? (
        <p role="alert" className="text-body-md text-error">
          {serverError}
        </p>
      ) : null}
      <div className="flex flex-col gap-2 sm:flex-row">
        <Button type="submit" disabled={pending} aria-busy={pending || undefined}>
          {pending ? "Saving..." : role ? "Save role" : "Create role"}
        </Button>
        <Button type="button" variant="outline" disabled={pending} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** Replaces one member's roles. */
function AssignRoles({
  organizationId,
  member,
  roles,
  onDone,
}: {
  organizationId: string;
  member: Membership;
  roles: readonly Role[];
  onDone: () => void;
}) {
  const replace = useReplaceMembershipRoles(organizationId);
  const [selected, setSelected] = useState<string[]>(member.roles.map((r) => r.id));
  const [serverError, setServerError] = useState<string | null>(null);

  async function save() {
    setServerError(null);
    try {
      await replace.mutateAsync({ membershipId: member.id, roleIds: selected });
      onDone();
    } catch (error) {
      setServerError(errorText(error));
    }
  }

  return (
    <fieldset className="grid gap-2 rounded-lg border border-outline-variant p-3">
      <legend className="px-1 text-label-lg text-on-surface">
        Roles for {member.display_name}
      </legend>
      {roles.map((role) => {
        const id = `assign-${member.id}-${role.id}`;
        return (
          <div key={role.id} className="flex items-center gap-3">
            <input
              id={id}
              type="checkbox"
              className="size-5 accent-primary"
              checked={selected.includes(role.id)}
              disabled={replace.isPending}
              onChange={(event) =>
                setSelected(
                  event.target.checked
                    ? [...selected, role.id]
                    : selected.filter((value) => value !== role.id),
                )
              }
            />
            <label htmlFor={id} className="flex min-h-10 flex-1 items-center text-body-md">
              {role.name}
            </label>
          </div>
        );
      })}
      {serverError ? (
        <p role="alert" className="text-body-md text-error">
          {serverError}
        </p>
      ) : null}
      <div className="flex flex-col gap-2 sm:flex-row">
        <Button
          type="button"
          disabled={replace.isPending}
          aria-busy={replace.isPending || undefined}
          onClick={() => void save()}
        >
          {replace.isPending ? "Saving..." : "Save roles"}
        </Button>
        <Button type="button" variant="outline" disabled={replace.isPending} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </fieldset>
  );
}

function MemberRoleAssignment({
  organizationId,
  roles,
}: {
  organizationId: string;
  roles: readonly Role[];
}) {
  const members = useMembers(organizationId, { status: "active", limit: 100 });
  const [editingId, setEditingId] = useState<string | null>(null);

  if (members.isPending) return <LoadingState label="Loading members..." />;
  if (members.isError) {
    return isForbidden(members.error) ? (
      <PermissionDeniedState
        title="Member roles unavailable"
        description="You need the members.view permission to assign roles to members."
      />
    ) : (
      <ErrorState
        title="Could not load members"
        onRetry={() => void members.refetch()}
        testId="role-members-error"
      />
    );
  }
  const assignable = members.data.items.filter((m) => !m.is_owner);
  if (assignable.length === 0) {
    return (
      <EmptyState
        title="No members to assign"
        description="Active members other than the Organization Owner appear here."
      />
    );
  }

  return (
    <ul className="grid gap-3">
      {assignable.map((member) => (
        <li key={member.id} className="grid gap-3 rounded-lg border border-outline-variant p-4">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="text-title-md break-words text-on-surface">{member.display_name}</p>
              <p className="text-body-md break-words text-on-surface-variant">
                {member.roles.length > 0
                  ? member.roles.map((r) => r.name).join(", ")
                  : "No roles"}
              </p>
            </div>
            {editingId === member.id ? null : (
              <Button
                type="button"
                variant="outline"
                className="min-h-10"
                onClick={() => setEditingId(member.id)}
              >
                Edit roles
                <span className="sr-only"> for {member.display_name}</span>
              </Button>
            )}
          </div>
          {editingId === member.id ? (
            <AssignRoles
              organizationId={organizationId}
              member={member}
              roles={roles}
              onDone={() => setEditingId(null)}
            />
          ) : null}
        </li>
      ))}
    </ul>
  );
}

function RolesContent({
  organizationId,
  callerCodes,
}: {
  organizationId: string;
  callerCodes: ReadonlySet<string>;
}) {
  const roles = useRoles(organizationId);
  const catalog = usePermissionCatalog();
  const deleteRole = useDeleteRole(organizationId);
  const [mode, setMode] = useState<{ kind: "create" } | { kind: "edit"; roleId: string } | null>(
    null,
  );
  const [deleting, setDeleting] = useState<Role | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  if (roles.isPending) return <LoadingState label="Loading roles..." />;
  if (roles.isError) {
    return isForbidden(roles.error) ? (
      <PermissionDeniedState />
    ) : (
      <ErrorState
        testId="roles-error"
        title="Could not load roles"
        onRetry={() => void roles.refetch()}
      />
    );
  }

  const list = roles.data;

  async function confirmDelete() {
    if (!deleting) return;
    setDeleteError(null);
    try {
      await deleteRole.mutateAsync(deleting.id);
    } catch (error) {
      setDeleteError(errorText(error));
    }
    setDeleting(null);
  }

  /** The permission checklist is never rendered without a loaded catalog. */
  function renderForm(role?: Role) {
    if (catalog.isPending) return <LoadingState label="Loading permissions..." />;
    if (catalog.isError) {
      return (
        <ErrorState
          testId="permissions-error"
          title="Could not load permissions"
          description="Roles cannot be created or edited until the permission list loads."
          onRetry={() => void catalog.refetch()}
        />
      );
    }
    return (
      <RoleForm
        key={role?.id ?? "new"}
        organizationId={organizationId}
        role={role}
        catalog={catalog.data}
        callerCodes={callerCodes}
        onDone={() => setMode(null)}
      />
    );
  }

  return (
    <div className="grid gap-6">
      <section aria-labelledby="roles-list-heading" className="grid gap-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <h2 id="roles-list-heading" className="text-title-lg text-on-surface">
            Roles
          </h2>
          {mode === null ? (
            <Button type="button" className="min-h-10" onClick={() => setMode({ kind: "create" })}>
              Create role
            </Button>
          ) : null}
        </div>

        {deleteError ? (
          <p role="alert" className="text-body-md text-error">
            {deleteError}
          </p>
        ) : null}

        {mode?.kind === "create" ? (
          <Card>
            <CardHeader>
              <CardTitle>Create role</CardTitle>
              <CardDescription>Choose permissions from the fixed list.</CardDescription>
            </CardHeader>
            <CardContent>{renderForm()}</CardContent>
          </Card>
        ) : null}

        {list.length === 0 ? (
          <EmptyState
            title="No roles yet"
            description="Create a role to group permissions for your core team."
          />
        ) : (
          <ul className="grid gap-3">
            {list.map((role) => (
              <li
                key={role.id}
                data-testid="role-item"
                className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4"
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <p className="text-title-md break-words text-on-surface">{role.name}</p>
                    {role.description ? (
                      <p className="text-body-md break-words text-on-surface-variant">
                        {role.description}
                      </p>
                    ) : null}
                    <p className="text-body-sm text-on-surface-variant">
                      {role.member_count} {role.member_count === 1 ? "member" : "members"},{" "}
                      {role.permission_codes.length}{" "}
                      {role.permission_codes.length === 1 ? "permission" : "permissions"}
                      {role.is_locked ? ", locked" : ""}
                    </p>
                  </div>
                  {role.is_locked ? null : (
                    <div className="flex flex-col gap-2 sm:flex-row">
                      <Button
                        type="button"
                        variant="outline"
                        className="min-h-10"
                        disabled={mode?.kind === "edit" && mode.roleId === role.id}
                        onClick={() => setMode({ kind: "edit", roleId: role.id })}
                      >
                        Edit<span className="sr-only"> role {role.name}</span>
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        className="min-h-10"
                        onClick={() => {
                          setDeleteError(null);
                          setDeleting(role);
                        }}
                      >
                        Delete<span className="sr-only"> role {role.name}</span>
                      </Button>
                    </div>
                  )}
                </div>
                {mode?.kind === "edit" && mode.roleId === role.id ? renderForm(role) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="role-assignment-heading" className="grid gap-4">
        <h2 id="role-assignment-heading" className="text-title-lg text-on-surface">
          Member roles
        </h2>
        <MemberRoleAssignment organizationId={organizationId} roles={list} />
      </section>

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title={`Delete role ${deleting?.name ?? ""}?`}
        consequence="The role is removed permanently. A role that members still hold cannot be deleted."
        confirmLabel="Delete role"
        pending={deleteRole.isPending}
        onConfirm={() => void confirmDelete()}
      />
    </div>
  );
}

export function RolesRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const access = useMyAccess(organizationId);
  const callerCodes = new Set(access.data?.permissions ?? []);

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="roles-heading"
        title="Roles and permissions"
        description="Group permissions into roles and assign them to members."
      />
      {organizationId ? (
        <PermissionGate
          allowed={callerCodes.has("roles.manage")}
          isLoading={access.isPending}
          isError={access.isError}
          onRetry={() => void access.refetch()}
        >
          <RolesContent organizationId={organizationId} callerCodes={callerCodes} />
        </PermissionGate>
      ) : (
        <ErrorState title="Could not load roles" />
      )}
    </div>
  );
}
