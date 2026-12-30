# Known Limitations

What version 1 does not do yet, on purpose or for lack of time. Each item names where it is handled today. Updated by spec `09-core-flow-live`.

## Attendees and tickets

| Limitation | Effect | Where |
|---|---|---|
| Guest registration has no email verification. | Anyone can register any email address once per event. The address is not proven to belong to the person. | `POST /public/organizations/{slug}/events/{event}/registrations`. Rate limits (20 per minute per client IP, 5 per minute per email) cap abuse. |
| A duplicate registration for the same event is visible as such. | A second registration with the same email for the same event gets 409 `already_registered`. This tells the caller that the email is registered for that event. The response is identical whether or not the email belongs to an account or to other events, so it never says whether an email is known to Joro. Hiding duplicates completely needs email verification (send the ticket by email instead of showing it). | `app/events/guest.py` (`DUPLICATE_MESSAGE`) |
| Only the attendee who holds the ticket link can see or cancel the ticket. | A lost link cannot be recovered. "My tickets" lists only links saved on this device. Email login for a full profile is future work. | `frontend/src/lib/tickets/device-tickets.ts` |
| Old ticket links put the token in the URL path. | Links made before spec 09 (`/tickets/<token>`) were sent to the web host on page load, so host logs may hold them. New links use the fragment (`/tickets#<token>`), which browsers never send. The page moves old links to the new form. | `frontend/src/routes/ticket-page.tsx` |
| The client IP for rate limits is the direct peer address. | Behind a proxy that does not pass the client address, every attendee shares one IP window. Proxy headers are not trusted because no proxy allowlist exists yet. | `app/ratelimit/public.py` (`client_ip`) |
| A guest who registers twice from two devices has one ticket on one device only. | The second device gets the duplicate message. | As above |

## Organizers and team

| Limitation | Effect | Where |
|---|---|---|
| Invitation email is a development simulation. | No email is sent. The organizer copies the one-time invitation link and sends it. The UI says so next to the link. | `POST /organizations/{id}/invitations`, `frontend/src/routes/team.tsx` |
| Ownership is not transferred from the Team page. | Owner is not offered in the invite or role select. Ownership transfer stays on its own route. | `RBAC_MATRIX.md` section 3.1 |
| The registrations CSV export stops at 10,000 rows. | A larger event gets 422 `export_too_large`. | `app/events/export.py` |
| The registrations search matches names only. | Emails are not searched, so the participant list stays free of email addresses. | `app.list_event_registrations` (seven-argument overload) |

## Explore events

| Limitation | Effect | Where |
|---|---|---|
| No city filter. | Neither organizations nor events have a city field. Explore filters by search text and organization category only. | Requirements D-1, `DESIGN_DEVIATIONS.md` |
| Category is the organization's category. | Events have no category of their own. | Requirements D-2 |
| Text search uses `ILIKE`. | Fine for version 1 data sizes. A trigram or full-text index is needed when the public event count grows large. | `app.public_search_events` |

## Payments

| Limitation | Effect | Where |
|---|---|---|
| Free events only. | A paid event shows "Payment is arranged with the organizer" and creates no registration and no ticket. | `app.register_guest`, `frontend/src/lib/data/demo-source.ts` (`PAID_EVENT_MESSAGE`) |
## Deployment
| Limitation | Effect | Where |
|---|---|---|
| Email confirmation needs real email delivery. | The built-in Supabase mailer sends only a few emails per hour, so signup confirmation and password reset fail for most users. Option (a), custom SMTP (Resend or Brevo free tier), keeps confirmation on and needs a verified sender, and free tiers cap daily volume. Option (b), turning "Confirm email" off for a demo, removes the mailbox step but lets anyone sign up with an address they do not own, and password reset still needs email. Use (b) only for a short demo with synthetic data. | docs/DEPLOYMENT.md section 4 |
| The free Render plan sleeps when idle. | The first request after 15 minutes idle takes about a minute. The smoke test and the browser may time out once. | ender.yaml |
| The free Render plan has no pre-deploy step. | Migrations are applied by hand with the Supabase CLI or the SQL Editor, not on deploy. | docs/DEPLOYMENT.md section 3 |
| Rate-limit counters live in process memory for public routes. | A restart or a sleep resets them. Client IP comes from X-Forwarded-For, trusted from any peer, which is only safe because Render is the sole entry point. | pp/api/public.py, ender.yaml start command |
| scripts/seed_demo.py was not run against a database in this session. | Its SQL follows the migration constraints but needs a first run on a disposable database before use on the demo project. | ackend/scripts/seed_demo.py |
