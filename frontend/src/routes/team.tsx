import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { useForm } from "react-hook-form";
import { useParams } from "react-router";
import { z } from "zod";
import { DemoBadge } from "@/components/demo-badge";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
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
import { useMyAccess } from "@/lib/api/permissions";
import { inviteTeamMember, isDemoUnavailable, useTeam } from "@/lib/data/demo-source";
import { cn } from "@/lib/utils";

const ROLES = [
  { value: "owner", label: "Owner" },
  { value: "manager", label: "Manager" },
  { value: "check_in_staff", label: "Check-in Staff" },
] as const;

const ROLE_LABEL: Record<string, string> = Object.fromEntries(
  ROLES.map((role) => [role.value, role.label]),
);

const inviteSchema = z.object({
  email: z.string().trim().email("Enter a valid email address.").max(254),
  role: z.enum(["owner", "manager", "check_in_staff"]),
});
type InviteInput = z.infer<typeof inviteSchema>;

function InviteForm() {
  const queryClient = useQueryClient();
  const form = useForm<InviteInput, unknown, InviteInput>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { email: "", role: "check_in_staff" },
  });
  const invite = useMutation({
    mutationFn: (values: InviteInput) => inviteTeamMember(values.email, values.role),
    onSuccess: async () => {
      form.reset({ email: "", role: form.getValues("role") });
      await queryClient.invalidateQueries({ queryKey: ["demo", "team"] });
    },
  });
  return (
    <Form {...form}>
      <form
        noValidate
        aria-label="Invite a team member"
        onSubmit={form.handleSubmit((values) => invite.mutate(values))}
        className="grid gap-4 rounded-lg border border-outline-variant bg-surface p-4 shadow-card sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_auto] sm:items-start"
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
                  {ROLES.map((role) => (
                    <option key={role.value} value={role.value}>
                      {role.label}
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
          {invite.isPending ? "Inviting..." : "Send invitation"}
        </Button>
        {invite.isError ? (
          <p role="alert" className="text-body-md text-error sm:col-span-3">
            {isDemoUnavailable(invite.error)
              ? "Invitations are not available yet."
              : "Could not send the invitation. Try again."}
          </p>
        ) : null}
      </form>
    </Form>
  );
}

export function TeamRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const access = useMyAccess(organizationId);
  const team = useTeam();

  const canView =
    access.data?.is_owner === true ||
    access.data?.permissions.includes("members.view") === true ||
    access.data?.permissions.includes("team.invite") === true;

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
  } else if (team.isPending) {
    body = <LoadingState label="Loading team..." />;
  } else if (team.isError && isDemoUnavailable(team.error)) {
    body = (
      <EmptyState
        testId="team-unavailable"
        icon={Users}
        title="The team list is not available yet"
        description="Team management arrives in a later update."
      />
    );
  } else if (team.isError) {
    body = (
      <ErrorState
        testId="team-error"
        title="Could not load the team"
        onRetry={() => void team.refetch()}
      />
    );
  } else if (team.data.length === 0) {
    body = <EmptyState testId="team-empty" icon={Users} title="No team members yet" />;
  } else {
    body = (
      <div className="grid gap-6">
        <InviteForm />
        <ul aria-label="Team" className="grid gap-3" data-testid="team-list">
          {team.data.map((entry) => (
            <li
              key={entry.id}
              className="grid gap-2 rounded-lg border border-outline-variant bg-surface p-4 shadow-card sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-center"
            >
              <div className="grid min-w-0 gap-0.5">
                <span className="text-title-md break-words text-on-surface">{entry.name}</span>
                <span className="text-body-md break-words text-on-surface-variant">
                  {entry.email}
                </span>
              </div>
              <StatusBadge tone="primary">{ROLE_LABEL[entry.role]}</StatusBadge>
              <StatusBadge tone={entry.status === "pending" ? "warning" : "success"}>
                {entry.status === "pending" ? "Pending invitation" : "Active"}
              </StatusBadge>
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="team-heading"
        title="Team"
        description="Owner, Manager, and Check-in Staff."
        eyebrow={team.isSuccess ? <DemoBadge /> : undefined}
      />
      {body}
    </div>
  );
}
