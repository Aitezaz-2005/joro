import { useQueryClient } from "@tanstack/react-query";
import { useMatch, useNavigate } from "react-router";

import { STATUS_LABELS } from "@/components/organization-status-screen";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useMyOrganizations } from "@/lib/api/organizations";
import { useSession } from "@/lib/auth/session-store";
import {
  readStored,
  resolveCurrentOrganization,
  writeStored,
} from "@/lib/org/current-organization";
import { orgPath } from "@/lib/org/paths";
import { cn } from "@/lib/utils";

/** Lets a user move between the organizations they belong to. */
export function OrganizationSwitcher({ className }: { className?: string }) {
  const organizations = useMyOrganizations();
  const { session } = useSession();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const match = useMatch("/organizations/:organizationId/*");

  const items = organizations.data?.items ?? [];
  if (items.length === 0) return null;

  const userId = session?.user.id ?? null;
  const routeId = match?.params.organizationId ?? null;
  const currentId =
    routeId !== null && items.some((item) => item.id === routeId)
      ? routeId
      : resolveCurrentOrganization(userId ? readStored(userId) : null, items);

  function handleChange(nextId: string) {
    if (nextId === currentId) return;
    if (currentId !== null) {
      // Drop cached data of the previous organization so it cannot appear in the next one.
      queryClient.removeQueries({
        predicate: ({ queryKey }) => queryKey[0] === "organizations" && queryKey[1] === currentId,
      });
    }
    if (userId) writeStored(userId, nextId);
    void navigate(orgPath(nextId));
  }

  return (
    <Select value={currentId ?? undefined} onValueChange={handleChange}>
      <SelectTrigger
        aria-label="Switch organization"
        className={cn("w-full min-w-0 bg-surface-container-low", className)}
      >
        <SelectValue placeholder="Select organization" />
      </SelectTrigger>
      <SelectContent>
        {items.map((item) => (
          <SelectItem key={item.id} value={item.id}>
            {item.name} ({STATUS_LABELS[item.status]})
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
