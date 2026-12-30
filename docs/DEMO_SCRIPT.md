# Demo Script

About 10 minutes. Use the deployed site, two normal browsers (or one normal and one private window), and synthetic data only.

Before you start: a Platform Administrator exists (`docs/DEPLOYMENT.md` section 5), email confirmation works or is off for the demo, and the backend is awake (open `<backend-url>/health/live` first, the free plan sleeps).

## 1. Organization signup
1. Window A: open the site, choose Sign up, create the organizer account (`organizer-a@example.com`), and confirm the email if required.
2. Register an organization: name "Demo Chess Society", category, short description. Expected: status Pending. The organizer cannot publish events yet.

## 2. Approval
1. Window B: sign in as the Platform Administrator and open the organization approvals list.
2. Open "Demo Chess Society" and approve it. Expected: status Approved.
3. Window A: refresh. Event creation is now available.

## 3. Create and publish an event
1. Window A: Events > New event. Title "Chess Night", format physical, a location, a start in the future, one free "General admission" ticket type with capacity 20.
2. Save, then Publish. Expected: status Published.
3. Open Explore in a private window. "Chess Night" is listed.

## 4. Guest registration and ticket
1. Window C (signed out): open the event and choose Register.
2. Enter a name and an email (`guest@example.com`). No password. Expected: a confirmation with a QR ticket and a private ticket link.
3. Open "My tickets". The ticket is listed on this device only.

## 5. Check-in
1. Window A: open the event's Attendance page.
2. Scan the guest's QR code (or enter the code). Expected: the guest is checked in and the checked-in count rises by one.

## 6. Duplicate scan rejected
1. Scan the same QR code again. Expected: rejected as already checked in. The count stays the same.

## 7. Another organization cannot see the data
1. Window D: sign in as a second organizer with a different approved organization (create one the same way as steps 1 and 2, or use the seeded "Demo Drama Society" if you own an account in it).
2. Open that organization's Events, Registrations and Attendance. Expected: no "Chess Night" data.
3. Paste the first organization's event URL (`/organizations/<id>/events/<id>`). Expected: not found. The API answers 404 for another organization's objects.

## Afterwards
Delete demo accounts in the Supabase dashboard (Authentication > Users) only if the database holds no real users.
