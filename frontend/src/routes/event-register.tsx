import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router";
import { DemoBadge } from "@/components/demo-badge";
import { PageHeader } from "@/components/page-header";
import { PublicLayout } from "@/components/public-layout";
import { ErrorState, LoadingState } from "@/components/states";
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
import { Input } from "@/components/ui/input";
import {
  guestRegistrationSchema,
  isDemoUnavailable,
  registerGuest,
  useEventPage,
  type EventPageModel,
  type GuestRegistrationInput,
} from "@/lib/data/demo-source";
import { formatDateTime } from "@/lib/events/time";
import { saveTicket } from "@/lib/tickets/device-tickets";

const UNAVAILABLE_MESSAGE =
  "Registration is not available yet. Ask the organizer for a ticket link.";

function RegisterForm({ event }: { event: EventPageModel }) {
  const navigate = useNavigate();
  const form = useForm<GuestRegistrationInput, unknown, GuestRegistrationInput>({
    resolver: zodResolver(guestRegistrationSchema),
    defaultValues: { name: "", email: "" },
  });
  const register = useMutation({
    mutationFn: (values: GuestRegistrationInput) => registerGuest(event.slug, event.id, values),
    onSuccess: (ticket) => {
      const saved = saveTicket(ticket);
      void navigate(`/tickets/${encodeURIComponent(ticket.token)}`, {
        state: saved ? null : { storageFailed: true },
      });
    },
  });

  if (event.reason) {
    return (
      <Alert variant="warning" data-testid="register-closed">
        <AlertDescription>
          <p>{event.reason} Registration is disabled.</p>
        </AlertDescription>
      </Alert>
    );
  }

  return (
    <Form {...form}>
      <form
        noValidate
        onSubmit={form.handleSubmit((values) => register.mutate(values))}
        className="grid gap-4"
      >
        <FormField
          control={form.control}
          name="name"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Name</FormLabel>
              <FormControl>
                <Input {...field} type="text" autoComplete="name" maxLength={120} />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <FormField
          control={form.control}
          name="email"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Email</FormLabel>
              <FormControl>
                <Input {...field} type="email" autoComplete="email" inputMode="email" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        {register.isError ? (
          <p role="alert" className="text-body-md text-error">
            {isDemoUnavailable(register.error)
              ? UNAVAILABLE_MESSAGE
              : "Could not register. Try again."}
          </p>
        ) : null}
        <Button type="submit" className="min-h-11 w-full sm:w-fit" disabled={register.isPending}>
          {register.isPending ? "Registering..." : "Get my ticket"}
        </Button>
      </form>
    </Form>
  );
}

export function EventRegisterRoute() {
  const { slug, eventId } = useParams();
  const query = useEventPage(slug, eventId);
  const back =
    slug && eventId
      ? `/s/${encodeURIComponent(slug)}/events/${encodeURIComponent(eventId)}`
      : "/explore";

  let body;
  if (query.isPending) {
    body = <LoadingState label="Loading event..." />;
  } else if (query.isError) {
    body = (
      <ErrorState
        testId="register-error"
        title="Could not load this event"
        onRetry={() => void query.refetch()}
      />
    );
  } else {
    body = (
      <div className="grid gap-6">
        <PageHeader
          titleId="register-heading"
          title="Register"
          eyebrow={query.data.isDemo ? <DemoBadge /> : undefined}
          description={`${query.data.title}, ${formatDateTime(query.data.startsAt)}`}
        />
        <RegisterForm event={query.data} />
      </div>
    );
  }

  return (
    <PublicLayout width="max-w-xl">
      <p className="mb-4 text-body-md">
        <Link className="text-primary underline" to={back}>
          Back to the event
        </Link>
      </p>
      {body}
    </PublicLayout>
  );
}
