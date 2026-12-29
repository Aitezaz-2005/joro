import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useRef, useState, type BaseSyntheticEvent } from "react";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import { PermissionGate } from "@/components/rbac";
import { ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import {
  useCreateEvent,
  useCreateTicketType,
  useEvent,
  useUpdateEvent,
  useUpdateTicketType,
  type EventModel,
  type TicketType,
} from "@/lib/api/events";
import { ApiError } from "@/lib/api/errors";
import { useMyAccess } from "@/lib/api/permissions";
import {
  DESCRIPTION_MAX,
  LOCATION_MAX,
  ONLINE_URL_MAX,
  TICKET_NAME_MAX,
  TITLE_MAX,
  buildEventInput,
  buildEventPatch,
  buildTicketInput,
  buildTicketPatch,
  defaultEventFormValues,
  emptyTicketRow,
  eventFormErrorMessage,
  eventFormSchema,
  eventToFormValues,
  type EventFormValues,
} from "@/lib/events/form-schema";
import { orgPath } from "@/lib/org/paths";

const SERVER_FIELDS = [
  "title",
  "description",
  "format",
  "visibility",
  "cost_designation",
  "starts_at",
  "ends_at",
  "registration_opens_at",
  "registration_closes_at",
  "location",
  "online_url",
] as const;

const ADVANCED_FIELDS = [
  "registration_opens_at",
  "registration_closes_at",
  "visibility",
  "description",
] as const;

const FORMAT_LABELS = { physical: "In person", online: "Online", hybrid: "In person and online" };
const COST_LABELS = { free: "Free", paid: "Paid" };
const VISIBILITY_LABELS = { public: "Public", members_only: "Members only" };

function eventsListPath(organizationId: string): string {
  return orgPath(organizationId, "events");
}

type EventFormBodyProps = {
  organizationId: string;
  /** The saved event. Absent while creating. */
  event?: EventModel;
  initialValues: EventFormValues;
  /** Submit once on mount, used to save ticket types right after the event was created. */
  autoSave?: boolean;
  onCreated: (event: EventModel, values: EventFormValues) => void;
};

function EventFormBody({
  organizationId,
  event,
  initialValues,
  autoSave = false,
  onCreated,
}: EventFormBodyProps) {
  const navigate = useNavigate();
  const createEvent = useCreateEvent(organizationId);
  const updateEvent = useUpdateEvent(organizationId, event?.id ?? "");
  const createTicket = useCreateTicketType(organizationId, event?.id ?? "");
  const updateTicket = useUpdateTicketType(organizationId, event?.id ?? "");
  const [formError, setFormError] = useState<string | null>(null);
  const [advancedOpen, setAdvancedOpen] = useState(false);

  // Server copies used to send only changed fields.
  const savedEvent = useRef<EventModel | undefined>(event);
  const savedTickets = useRef(new Map<string, TicketType>());
  useEffect(() => {
    for (const ticket of event?.ticket_types ?? []) savedTickets.current.set(ticket.id, ticket);
  }, [event]);

  const form = useForm<EventFormValues>({
    resolver: zodResolver(eventFormSchema),
    defaultValues: initialValues,
  });
  const tickets = useFieldArray({ control: form.control, name: "ticket_types", keyName: "key" });
  const format = useWatch({ control: form.control, name: "format" });
  const cost = useWatch({ control: form.control, name: "cost_designation" });

  const showLocation = format === "physical" || format === "hybrid";
  const showLink = format === "online" || format === "hybrid";
  // Format, visibility, and cost cannot change once the event is published.
  const structureLocked = event?.status === "published";
  const pending =
    createEvent.isPending ||
    updateEvent.isPending ||
    createTicket.isPending ||
    updateTicket.isPending;

  function applyServerError(error: unknown) {
    if (error instanceof ApiError && error.status === 422) {
      let matched = false;
      for (const detail of error.details ?? []) {
        const field = SERVER_FIELDS.find((f) => detail.loc.includes(f));
        if (field) {
          form.setError(field, { message: detail.msg });
          if ((ADVANCED_FIELDS as readonly string[]).includes(field)) setAdvancedOpen(true);
          matched = true;
        }
      }
      if (matched) return;
    }
    setFormError(eventFormErrorMessage(error instanceof ApiError ? error.code : null));
  }

  async function saveTickets(values: EventFormValues): Promise<boolean> {
    for (let index = 0; index < values.ticket_types.length; index += 1) {
      const row = values.ticket_types[index];
      if (!row) continue;
      try {
        if (row.id === "") {
          const created = await createTicket.mutateAsync(
            buildTicketInput(row, values.cost_designation),
          );
          savedTickets.current.set(created.id, created);
          form.setValue(`ticket_types.${index}.id`, created.id);
        } else {
          const original = savedTickets.current.get(row.id);
          if (!original) continue;
          const patch = buildTicketPatch(row, original, values.cost_designation);
          if (Object.keys(patch).length === 0) continue;
          const updated = await updateTicket.mutateAsync({ ticketTypeId: row.id, patch });
          savedTickets.current.set(updated.id, updated);
        }
      } catch (error) {
        const name = row.name.trim();
        const reason = eventFormErrorMessage(error instanceof ApiError ? error.code : null);
        setFormError(`Ticket type "${name}" was not saved. ${reason}`);
        return false;
      }
    }
    return true;
  }

  async function onSubmit(values: EventFormValues) {
    if (pending) return;
    setFormError(null);
    const current = savedEvent.current;

    if (!current) {
      let created: EventModel;
      try {
        created = await createEvent.mutateAsync(buildEventInput(values));
      } catch (error) {
        applyServerError(error);
        return;
      }
      if (values.ticket_types.length === 0) {
        void navigate(`${eventsListPath(organizationId)}/${encodeURIComponent(created.id)}`);
      } else {
        // Remount with the saved event so the ticket type hooks use its ID.
        onCreated(created, values);
      }
      return;
    }

    let latest = current;
    const patch = buildEventPatch(values, current);
    if (Object.keys(patch).length > 0) {
      try {
        latest = await updateEvent.mutateAsync(patch);
        savedEvent.current = latest;
      } catch (error) {
        applyServerError(error);
        return;
      }
    }
    if (await saveTickets(values)) {
      void navigate(`${eventsListPath(organizationId)}/${encodeURIComponent(latest.id)}`);
    }
  }

  function submit(e?: BaseSyntheticEvent) {
    return form.handleSubmit(onSubmit, (errors) => {
      const salesError = Array.isArray(errors.ticket_types)
        ? errors.ticket_types.some((row) => row?.sales_open_at || row?.sales_close_at)
        : false;
      if (salesError || ADVANCED_FIELDS.some((field) => errors[field])) setAdvancedOpen(true);
    })(e);
  }
  const autoSaved = useRef(false);
  useEffect(() => {
    if (autoSave && !autoSaved.current) {
      autoSaved.current = true;
      void submit();
    }
    // Runs once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <Form {...form}>
      <form
        onSubmit={(e) => void submit(e)}
        noValidate
        aria-label={event ? "Edit event" : "Create event"}
        className="grid gap-6"
      >
        {autoSave && event ? (
          <Alert variant="success" role="status">
            <AlertTitle>Event saved as a draft</AlertTitle>
            <AlertDescription>Saving the ticket types now.</AlertDescription>
          </Alert>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle>Essentials</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4">
            <FormField
              control={form.control}
              name="title"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Title</FormLabel>
                  <FormControl>
                    <Input {...field} type="text" maxLength={TITLE_MAX} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <FormField
              control={form.control}
              name="format"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Format</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={structureLocked}
                  >
                    <FormControl>
                      <SelectTrigger ref={field.ref} onBlur={field.onBlur} className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                    </FormControl>
                    <SelectContent>
                      {Object.entries(FORMAT_LABELS).map(([value, label]) => (
                        <SelectItem key={value} value={value}>
                          {label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {structureLocked ? (
                    <FormDescription>The format cannot change after publishing.</FormDescription>
                  ) : null}
                  <FormMessage />
                </FormItem>
              )}
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField
                control={form.control}
                name="starts_at"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Starts</FormLabel>
                    <FormControl>
                      <Input {...field} type="datetime-local" />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <FormField
                control={form.control}
                name="ends_at"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Ends</FormLabel>
                    <FormControl>
                      <Input {...field} type="datetime-local" />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
            </div>
            <p className="text-body-md text-on-surface-variant">
              Times are in your local time zone.
            </p>
            {showLocation ? (
              <FormField
                control={form.control}
                name="location"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Location</FormLabel>
                    <FormControl>
                      <Input {...field} type="text" maxLength={LOCATION_MAX} />
                    </FormControl>
                    <FormDescription>Required before the event can be published.</FormDescription>
                    <FormMessage />
                  </FormItem>
                )}
              />
            ) : null}
            {showLink ? (
              <FormField
                control={form.control}
                name="online_url"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Online link</FormLabel>
                    <FormControl>
                      <Input
                        {...field}
                        type="url"
                        maxLength={ONLINE_URL_MAX}
                        placeholder="https://"
                        autoCapitalize="none"
                        spellCheck={false}
                      />
                    </FormControl>
                    <FormDescription>
                      Required before the event can be published. Must start with https://.
                    </FormDescription>
                    <FormMessage />
                  </FormItem>
                )}
              />
            ) : null}
            <FormField
              control={form.control}
              name="cost_designation"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Cost</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={structureLocked}
                  >
                    <FormControl>
                      <SelectTrigger ref={field.ref} onBlur={field.onBlur} className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                    </FormControl>
                    <SelectContent>
                      {Object.entries(COST_LABELS).map(([value, label]) => (
                        <SelectItem key={value} value={value}>
                          {label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormDescription>
                    {cost === "paid"
                      ? "Registrations stay pending until a payment is verified. Payment verification is not available yet."
                      : "Registrations are confirmed at once and get a QR ticket."}
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Ticket types</CardTitle>
            <CardDescription>
              Add at least one ticket type before publishing.
              {cost === "paid" ? " Prices are in PKR." : ""}
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4">
            {tickets.fields.length === 0 ? (
              <p className="text-body-md text-on-surface-variant">No ticket types yet.</p>
            ) : null}
            {tickets.fields.map((ticket, index) => (
              <fieldset
                key={ticket.key}
                className="grid gap-4 rounded-lg border border-outline-variant p-4"
              >
                <legend className="px-1 text-label-lg text-on-surface">
                  Ticket type {index + 1}
                </legend>
                <FormField
                  control={form.control}
                  name={`ticket_types.${index}.name`}
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Name</FormLabel>
                      <FormControl>
                        <Input {...field} type="text" maxLength={TICKET_NAME_MAX} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <div className="grid gap-4 sm:grid-cols-2">
                  {cost === "paid" ? (
                    <FormField
                      control={form.control}
                      name={`ticket_types.${index}.price`}
                      render={({ field }) => (
                        <FormItem>
                          <FormLabel>Price (PKR)</FormLabel>
                          <FormControl>
                            <Input {...field} type="text" inputMode="decimal" placeholder="1500" />
                          </FormControl>
                          <FormMessage />
                        </FormItem>
                      )}
                    />
                  ) : null}
                  <FormField
                    control={form.control}
                    name={`ticket_types.${index}.capacity`}
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>Capacity</FormLabel>
                        <FormControl>
                          <Input {...field} type="text" inputMode="numeric" />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                </div>
                {ticket.id === "" ? (
                  <div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={pending}
                      onClick={() => tickets.remove(index)}
                    >
                      <Trash2 aria-hidden="true" />
                      Remove ticket type
                    </Button>
                  </div>
                ) : null}
              </fieldset>
            ))}
            <div>
              <Button
                type="button"
                variant="outline"
                disabled={pending}
                onClick={() => tickets.append(emptyTicketRow())}
              >
                <Plus aria-hidden="true" />
                Add ticket type
              </Button>
            </div>
          </CardContent>
        </Card>

        <details
          open={advancedOpen}
          onToggle={(e) => setAdvancedOpen(e.currentTarget.open)}
          className="rounded-lg border border-outline-variant bg-surface"
        >
          <summary className="cursor-pointer px-4 py-3 text-title-md text-on-surface">
            Advanced options
          </summary>
          <div className="grid gap-4 px-4 pb-4">
            <FormField
              control={form.control}
              name="description"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Description</FormLabel>
                  <FormControl>
                    <Textarea {...field} rows={5} maxLength={DESCRIPTION_MAX} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <FormField
              control={form.control}
              name="visibility"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Visibility</FormLabel>
                  <Select
                    value={field.value}
                    onValueChange={field.onChange}
                    disabled={structureLocked}
                  >
                    <FormControl>
                      <SelectTrigger ref={field.ref} onBlur={field.onBlur} className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                    </FormControl>
                    <SelectContent>
                      {Object.entries(VISIBILITY_LABELS).map(([value, label]) => (
                        <SelectItem key={value} value={value}>
                          {label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <FormMessage />
                </FormItem>
              )}
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField
                control={form.control}
                name="registration_opens_at"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Registration opens</FormLabel>
                    <FormControl>
                      <Input {...field} type="datetime-local" />
                    </FormControl>
                    <FormDescription>Leave empty to open at creation.</FormDescription>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <FormField
                control={form.control}
                name="registration_closes_at"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Registration closes</FormLabel>
                    <FormControl>
                      <Input {...field} type="datetime-local" />
                    </FormControl>
                    <FormDescription>Leave empty to close when the event starts.</FormDescription>
                    <FormMessage />
                  </FormItem>
                )}
              />
            </div>
            {tickets.fields.length > 0 ? (
              <div className="grid gap-4">
                <p className="text-label-lg text-on-surface">Ticket sales windows</p>
                <p className="text-body-md text-on-surface-variant">
                  Leave empty to follow the registration window.
                </p>
                {tickets.fields.map((ticket, index) => (
                  <div key={ticket.key} className="grid gap-4 sm:grid-cols-2">
                    <FormField
                      control={form.control}
                      name={`ticket_types.${index}.sales_open_at`}
                      render={({ field }) => (
                        <FormItem>
                          <FormLabel>Ticket type {index + 1} sales open</FormLabel>
                          <FormControl>
                            <Input {...field} type="datetime-local" />
                          </FormControl>
                          <FormMessage />
                        </FormItem>
                      )}
                    />
                    <FormField
                      control={form.control}
                      name={`ticket_types.${index}.sales_close_at`}
                      render={({ field }) => (
                        <FormItem>
                          <FormLabel>Ticket type {index + 1} sales close</FormLabel>
                          <FormControl>
                            <Input {...field} type="datetime-local" />
                          </FormControl>
                          <FormMessage />
                        </FormItem>
                      )}
                    />
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        </details>

        {formError ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{formError}</AlertDescription>
          </Alert>
        ) : null}

        <div className="flex flex-col gap-2 sm:flex-row">
          <Button type="submit" disabled={pending} aria-busy={pending || undefined}>
            {pending ? "Saving..." : event ? "Save changes" : "Create event"}
          </Button>
          <Button asChild variant="outline">
            <Link
              to={
                event
                  ? `${eventsListPath(organizationId)}/${encodeURIComponent(event.id)}`
                  : eventsListPath(organizationId)
              }
            >
              Cancel
            </Link>
          </Button>
        </div>
      </form>
    </Form>
  );
}

/** Edit mode loads the event first. Only an event that is still editable shows the form. */
function EditEvent({ organizationId, eventId }: { organizationId: string; eventId: string }) {
  const query = useEvent(organizationId, eventId);
  if (query.isPending) return <LoadingState label="Loading event…" />;
  if (query.isError) {
    if (query.error instanceof ApiError && query.error.status === 403) {
      return <PermissionDeniedState />;
    }
    if (query.error instanceof ApiError && query.error.status === 404) {
      return (
        <ErrorState
          title="Event not found"
          description="It may have been removed or you may not have access."
        />
      );
    }
    return <ErrorState title="Could not load the event" onRetry={() => void query.refetch()} />;
  }
  const event = query.data;
  if (event.status === "cancelled" || event.status === "completed" || event.status === "archived") {
    return (
      <Alert variant="warning" role="status" data-testid="event-locked">
        <AlertTitle>This event can no longer be edited</AlertTitle>
        <AlertDescription>
          Events that are cancelled, completed, or archived are read only.
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <EventFormBody
      key={event.id}
      organizationId={organizationId}
      event={event}
      initialValues={eventToFormValues(event)}
      onCreated={() => undefined}
    />
  );
}

export function EventFormRoute() {
  const { organizationId, eventId } = useParams<{ organizationId: string; eventId: string }>();
  const access = useMyAccess(organizationId);
  const [created, setCreated] = useState<{ event: EventModel; values: EventFormValues } | null>(
    null,
  );
  if (!organizationId) return <ErrorState title="Organization not found" />;

  const allowed = access.data?.permissions.includes("events.manage") ?? false;
  const editing = Boolean(eventId);

  let body;
  if (editing && eventId) {
    body = <EditEvent organizationId={organizationId} eventId={eventId} />;
  } else if (created) {
    body = (
      <EventFormBody
        key={created.event.id}
        organizationId={organizationId}
        event={created.event}
        initialValues={created.values}
        autoSave
        onCreated={() => undefined}
      />
    );
  } else {
    body = (
      <EventFormBody
        organizationId={organizationId}
        initialValues={defaultEventFormValues()}
        onCreated={(event, values) => setCreated({ event, values })}
      />
    );
  }

  return (
    <div className="mx-auto grid w-full max-w-3xl gap-6">
      <PageHeader
        title={editing ? "Edit event" : "Create event"}
        description="Start with the essentials. Everything else has a sensible default."
      />
      <PermissionGate
        allowed={allowed}
        isLoading={access.isPending}
        isError={access.isError}
        onRetry={() => void access.refetch()}
      >
        {body}
      </PermissionGate>
    </div>
  );
}
