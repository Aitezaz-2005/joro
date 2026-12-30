import { zodResolver } from "@hookform/resolvers/zod";
import { Users } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useParams } from "react-router";
import { z } from "zod";
import { PageHeader } from "@/components/page-header";
import { ConfirmDialog } from "@/components/rbac/confirm-dialog";
import { CopyOnceField } from "@/components/rbac/copy-once-field";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form";
import { fieldClasses, Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import { useCreateInvitation, useInvitations } from "@/lib/api/invitations";
import {
  useDecideMembership,
  useMembers,
  useReplaceMembershipRoles,
  type Membership,
} from "@/lib/api/members";
import { useMyAccess } from "@/lib/api/permissions";
import { useRoles } from "@/lib/api/roles";
import {
  ASSIGNABLE_TEAM_ROLES,
  TEAM_ROLE_LABEL,
  teamErrorMessage,
  teamRoleIds,
  teamRoleOf,
  type AssignableTeamRole,
  type TeamRoleIds,
} from "@/lib/team/team-roles";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;

const inviteSchema = z.object({
  email: z.string().trim().email("Enter a valid email address.").max(254),
  role: z.enum(["manager", "check_in_staff"]),
});
type InviteInput = z.infer<typeof inviteSchema>;

function errorText(error: unknown): string {
  return teamErrorMessage(error instanceof ApiError ? error.code : undefined);
}

function InviteForm({ organizationId, ids }: { organizationId: string; ids: TeamRoleIds }) {
  const invite = useCreateInvitation(organizationId);
  // The one-time link lives in component state only and is cleared on the next invite.
  const [link, setLink] = useState<string | null>(null);
  const form = useForm<InviteInput, unknown, InviteInput>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { email: "", role: "check_in_staff" },
  });

  async function onSubmit(values: InviteInput) {
    setLink(null);
    const roleId = ids[values.role];
    if (!roleId) return;
    const created = await invite.mutateAsync({ email: values.email, role_ids: [roleId] });
    setLink(`${window.location.origin}${created.accept_path}`);
    form.reset({ email: "", role: values.role });
  }

  return (
    <div className="grid gap-4 rounded-lg border border-outline-variant bg-surface p-4 shadow-card">
      <Form {...form}>
        <form
          noValidate
          aria-label="Invite a team member"
          onSubmit={form.handleSubmit((values) => onSubmit(values).catch(() => undefined))}
          className="grid gap-4 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_auto] sm:items-start"
        >
          <FormField
            control={form.control}
            name="email"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Email</FormLabel>
                <FormControl>
                  <Input {...field} type="email" autoComplete="off" />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <FormField
            control={form.control}
            name="role"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Role</FormLabel>
                <FormControl>
                  <select {...field} className={cn(fieldClasses, "h-11 px-3")}>
                    {ASSIGNABLE_TEAM_ROLES.map((role) => (
                      <option key={role} value={role}>
                        {TEAM_ROLE_LABEL[role]}
                      </option>
                    ))}
                  </select>
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <Button
            type="submit"
            className="min-h-11 w-full sm:mt-[1.625rem] sm:w-auto"
            disabled={invite.isPending}
          >
            {invite.isPending ? "Creating..." : "Create invitation link"}
          </Button>
          {invite.isError ? (
            <p role="alert" className="text-body-md text-error sm:col-span-3">
              {errorText(invite.error)}
            </p>
          ) : null}
        </form>
      </Form>
      <p className="text-body-md text-on-surface-variant">
        Email sending is simulated in this version. Copy the link and send it to the person
        yourself.
      </p>
      {link ? <CopyOnceField link={link} /> : null}
    </div>
  );
}

function MemberRow({
  organizationId,
  member,
  ids,
  canChangeRole,
  canRemove,
  isSelf,
}: {
  organizationId: string;
  member: Membership;
  ids: TeamRoleIds;
  canChangeRole: boolean;
  canRemove: boolean;
  isSelf: boolean;
}) {
  const role = teamRoleOf(member, ids);
  const replace = useReplaceMembershipRoles(organizationId);
  const decide = useDecideMembership(organizationId);
  const [confirming, setConfirming] = useState(false);
  const editable = !member.is_owner && !isSelf;
  const error = replace.error ?? decide.error;

  function changeRole(next: AssignableTeamRole) {
    const roleId = ids[next];
    if (roleId) replace.mutate({ membershipId: member.id, roleIds: [roleId] });
  }

  return (
    <li className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4 shadow-card sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
      <div className="grid min-w-0 gap-0.5">
        <span className="text-title-md break-words text-on-surface">{member.display_name}</span>
        {member.email ? (
          <span className="text-body-md break-words text-on-surface-variant">{member.email}</span>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-2 sm:flex-nowrap">
        {editable && canChangeRole ? (
          <select
            aria-label={`Role of ${member.display_name}`}
            value={role === "manager" || role === "check_in_staff" ? role : ""}
            disabled={replace.isPending}
            onChange={(event) => changeRole(event.target.value as AssignableTeamRole)}
            className={cn(fieldClasses, "h-10 px-3")}
          >
            {role === null ? <option value="">No team role</option> : null}
            {ASSIGNABLE_TEAM_ROLES.map((value) => (
              <option key={value} value={value}>
                {TEAM_ROLE_LABEL[value]}
              </option>
            ))}
          </select>
        ) : (
          <StatusBadge tone="primary">{role ? TEAM_ROLE_LABEL[role] : "Member"}</StatusBadge>
        )}
        {editable && canRemove ? (
          <Button
            type="button"
            variant="outline"
            className="min-h-10"
            onClick={() => setConfirming(true)}
          >
            Remove
          </Button>
        ) : null}
      </div>
      {error ? (
        <p role="alert" className="text-body-md text-error sm:col-span-2">
          {errorText(error)}
        </p>
      ) : null}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Remove ${member.display_name}?`}
        consequence="They lose access to this organization's events and check-in right away."
        confirmLabel="Remove"
        pending={decide.isPending}
        onConfirm={() =>
          decide.mutate(
            { membershipId: member.id, decision: "remove" },
            { onSettled: () => setConfirming(false) },
          )
        }
      />
    </li>
  );
}

export function TeamRoute() {
  const { organizationId = "" } = useParams<{ organizationId: string }>();
  const access = useMyAccess(organizationId);
  const [offset, setOffset] = useState(0);

  const permissions = new Set(access.data?.permissions ?? []);
  const isOwner = access.data?.is_owner === true;
  const canView = isOwner || permissions.has("members.view");
  const canInvite = isOwner || permissions.has("team.invite");
  const canChangeRole = isOwner || permissions.has("roles.manage");
  const canRemove = isOwner || permissions.has("members.manage");

  const members = useMembers(canView ? organizationId : undefined, {
    status: "active",
    limit: PAGE_SIZE,
    offset,
  });
  const roles = useRoles(canView ? organizationId : undefined);
  const invitations = useInvitations(canInvite ? organizationId : undefined, {
    status: "pending",
    limit: 10,
  });
  const ids = teamRoleIds(roles.data ?? []);

  let body;
  if (access.isPending) {
    body = <LoadingState label="Loading team..." />;
  } else if (access.isSuccess && !canView) {
    body = (
      <PermissionDeniedState
        testId="team-permission-denied"
        description="You do not have permission to manage the team."
      />
    );
  } else if (members.isPending || roles.isPending) {
    body = <LoadingState label="Loading team..." />;
  } else if (members.isError || roles.isError) {
    body = (
      <ErrorState
        testId="team-error"
        title="Could not load the team"
        onRetry={() => {
          void members.refetch();
          void roles.refetch();
        }}
      />
    );
  } else {
    const page = members.data;
    const pending = invitations.data?.items ?? [];
    body = (
      <div className="grid gap-6">
        {canInvite ? <InviteForm organizationId={organizationId} ids={ids} /> : null}
        {page.items.length === 0 ? (
          <EmptyState testId="team-empty" icon={Users} title="No team members yet" />
        ) : (
          <ul aria-label="Team" className="grid gap-3" data-testid="team-list">
            {page.items.map((member) => (
              <MemberRow
                key={member.id}
                organizationId={organizationId}
                member={member}
                ids={ids}
                canChangeRole={canChangeRole}
                canRemove={canRemove}
                isSelf={member.id === access.data?.membership_id}
              />
            ))}
          </ul>
        )}
        {page.total > PAGE_SIZE ? (
          <nav
            aria-label="Team pages"
            className="flex flex-wrap items-center justify-between gap-2"
          >
            <Button
              type="button"
              variant="outline"
              className="min-h-10"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              Previous
            </Button>
            <span className="text-body-md text-on-surface-variant">
              {offset + 1} to {Math.min(offset + PAGE_SIZE, page.total)} of {page.total}
            </span>
            <Button
              type="button"
              variant="outline"
              className="min-h-10"
              disabled={offset + PAGE_SIZE >= page.total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Next
            </Button>
          </nav>
        ) : null}
        {pending.length > 0 ? (
          <section aria-labelledby="pending-heading" className="grid gap-3">
            <h2 id="pending-heading" className="text-title-lg text-on-surface">
              Pending invitations
            </h2>
            <ul className="grid gap-3" data-testid="team-pending">
              {pending.map((invitation) => {
                const role =
                  invitation.role_ids[0] === ids.manager
                    ? TEAM_ROLE_LABEL.manager
                    : TEAM_ROLE_LABEL.check_in_staff;
                return (
                  <li
                    key={invitation.id}
                    className="grid gap-2 rounded-lg border border-outline-variant bg-surface p-4 shadow-card sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-center"
                  >
                    <span className="text-body-md break-words text-on-surface">
                      {invitation.email}
                    </span>
                    <StatusBadge tone="primary">{role}</StatusBadge>
                    <StatusBadge tone="warning">Pending invitation</StatusBadge>
                  </li>
                );
              })}
            </ul>
          </section>
        ) : null}
        <Alert>
          <AlertDescription>
            <p>
              Owner controls the organization. Manager runs events, registrations, and the team.
              Check-in Staff only scans tickets at the door.
            </p>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="team-heading"
        title="Team"
        description="Owner, Manager, and Check-in Staff."
      />
      {body}
    </div>
  );
}
