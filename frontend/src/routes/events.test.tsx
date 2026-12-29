import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import type { EventModel } from "@/lib/api/events";

const mocks = vi.hoisted(() => ({
  useEvents: vi.fn(),
  useEvent: vi.fn(),
  useMyAccess: vi.fn(),
  mutate: vi.fn(),
}));

vi.mock("@/lib/api/events", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/events")>();
  return {
    ...actual,
    useEvents: mocks.useEvents,
    useEvent: mocks.useEvent,
    useTransitionEvent: () => ({ mutate: mocks.mutate, isPending: false }),
  };
});

vi.mock("@/lib/api/permissions", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/permissions")>();
  return { ...actual, useMyAccess: mocks.useMyAccess };
});

import { EventDetailRoute } from "./event-detail";
import { EventsRoute } from "./events";

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const HOUR = 3_600_000;

function makeEvent(overrides: Partial<EventModel> = {}): EventModel {
  const now = Date.now();
  return {
    id: "e1",
    title: "Spring Meetup",
    description: "Come along.",
    format: "physical",
    visibility: "public",
    cost_designation: "free",
    starts_at: new Date(now + 48 * HOUR).toISOString(),
    ends_at: new Date(now + 50 * HOUR).toISOString(),
    registration_opens_at: new Date(now - HOUR).toISOString(),
    registration_closes_at: new Date(now + 24 * HOUR).toISOString(),
    location: "Hall A",
    online_url: null,
    status: "published",
    registration_state: "registration_open",
    timing_state: null,
    ticket_types: [],
    ...overrides,
  };
}

function access(permissions: string[]) {
  mocks.useMyAccess.mockReturnValue({
    isPending: false,
    isError: false,
    error: null,
    data: { membership_id: "m1", is_owner: false, permissions },
    refetch: vi.fn(),
  });
}

function renderList() {
  return render(
    <MemoryRouter initialEntries={[`/organizations/${ORG}/events`]}>
      <Routes>
        <Route path="/organizations/:organizationId/events" element={<EventsRoute />} />
      </Routes>
    </MemoryRouter>,
  );
}

function renderDetail() {
  return render(
    <MemoryRouter initialEntries={[`/organizations/${ORG}/events/e1`]}>
      <Routes>
        <Route
          path="/organizations/:organizationId/events/:eventId"
          element={<EventDetailRoute />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

function listResult(items: EventModel[], next: string | null = null) {
  return {
    isPending: false,
    isError: false,
    error: null,
    data: { items, next_cursor: next },
    refetch: vi.fn(),
  };
}

function errorResult(status: number, refetch = vi.fn()) {
  return {
    isPending: false,
    isError: true,
    error: new ApiError({ status, code: "x", message: "x" }),
    data: undefined,
    refetch,
  };
}

function detailResult(event: EventModel) {
  return { isPending: false, isError: false, error: null, data: event, refetch: vi.fn() };
}

beforeEach(() => {
  vi.clearAllMocks();
  access(["events.manage"]);
});

describe("events list states", () => {
  it("shows loading", () => {
    mocks.useEvents.mockReturnValue({ isPending: true, isError: false });
    renderList();
    expect(screen.getByText("Loading events…")).toBeTruthy();
  });

  it("shows empty state with a create action for managers", () => {
    mocks.useEvents.mockReturnValue(listResult([]));
    renderList();
    expect(screen.getByTestId("events-empty").textContent).toContain("No events yet.");
    expect(screen.getAllByRole("link", { name: "Create event" }).length).toBeGreaterThan(0);
  });

  it("hides create action without events.manage", () => {
    access([]);
    mocks.useEvents.mockReturnValue(listResult([]));
    renderList();
    expect(screen.getByTestId("events-empty")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Create event" })).toBeNull();
  });

  it("shows error and retries", () => {
    const refetch = vi.fn();
    mocks.useEvents.mockReturnValue(errorResult(500, refetch));
    renderList();
    expect(screen.getByTestId("events-error")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("shows permission denied on 403", () => {
    mocks.useEvents.mockReturnValue(errorResult(403));
    renderList();
    expect(screen.getByTestId("events-denied")).toBeTruthy();
  });

  it("shows permission denied when access check is forbidden", () => {
    mocks.useMyAccess.mockReturnValue({
      isPending: false,
      isError: true,
      error: new ApiError({ status: 403, code: "x", message: "x" }),
      data: undefined,
      refetch: vi.fn(),
    });
    renderList();
    expect(screen.getByTestId("events-denied")).toBeTruthy();
  });

  it("lists drafts the server returns and links to detail", () => {
    mocks.useEvents.mockReturnValue(
      listResult([makeEvent({ id: "d1", title: "Draft Gala", status: "draft" })]),
    );
    renderList();
    const link = screen.getByRole("link", { name: "Draft Gala" });
    expect(link.getAttribute("href")).toBe(`/organizations/${ORG}/events/d1`);
  });

  it("requests the status filter and clears it from the empty state", () => {
    mocks.useEvents.mockReturnValue(listResult([]));
    renderList();
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    expect(mocks.useEvents).toHaveBeenLastCalledWith(ORG, {
      status: "draft",
      limit: 20,
      cursor: undefined,
    });
    expect(screen.getByText("No events match this filter.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear filter" }));
    expect(mocks.useEvents).toHaveBeenLastCalledWith(ORG, {
      status: undefined,
      limit: 20,
      cursor: undefined,
    });
  });
});

describe("event detail states", () => {
  it("shows loading", () => {
    mocks.useEvent.mockReturnValue({ isPending: true, isError: false });
    renderDetail();
    expect(screen.getByText("Loading event…")).toBeTruthy();
  });

  it("shows error with retry", () => {
    const refetch = vi.fn();
    mocks.useEvent.mockReturnValue(errorResult(500, refetch));
    renderDetail();
    expect(screen.getByTestId("event-error")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("shows permission denied on 403", () => {
    mocks.useEvent.mockReturnValue(errorResult(403));
    renderDetail();
    expect(screen.getByTestId("event-denied")).toBeTruthy();
  });

  it("shows not found on 404", () => {
    mocks.useEvent.mockReturnValue(errorResult(404));
    renderDetail();
    expect(screen.getByTestId("event-not-found")).toBeTruthy();
  });

  it("draft with manage and publish shows Publish, Edit, Cancel event only", () => {
    access(["events.manage", "events.publish"]);
    mocks.useEvent.mockReturnValue(detailResult(makeEvent({ status: "draft" })));
    renderDetail();
    expect(screen.getByRole("button", { name: "Publish" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Edit" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Cancel event" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Complete" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Archive" })).toBeNull();
  });

  it("manage without publish hides Publish", () => {
    access(["events.manage"]);
    mocks.useEvent.mockReturnValue(detailResult(makeEvent({ status: "draft" })));
    renderDetail();
    expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
    expect(screen.getByRole("link", { name: "Edit" })).toBeTruthy();
  });

  it("without manage no management actions are shown", () => {
    access(["events.publish"]);
    mocks.useEvent.mockReturnValue(detailResult(makeEvent({ status: "published" })));
    renderDetail();
    expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cancel event" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
  });

  it("published and not ended hides Complete; ended shows it", () => {
    mocks.useEvent.mockReturnValue(detailResult(makeEvent({ status: "published" })));
    const first = renderDetail();
    expect(screen.queryByRole("button", { name: "Complete" })).toBeNull();
    first.unmount();

    mocks.useEvent.mockReturnValue(
      detailResult(
        makeEvent({
          status: "published",
          starts_at: new Date(Date.now() - 3 * HOUR).toISOString(),
          ends_at: new Date(Date.now() - HOUR).toISOString(),
        }),
      ),
    );
    renderDetail();
    expect(screen.getByRole("button", { name: "Complete" })).toBeTruthy();
  });

  it("completed and cancelled events show Archive and no Edit or Cancel", () => {
    for (const status of ["completed", "cancelled"] as const) {
      mocks.useEvent.mockReturnValue(detailResult(makeEvent({ status })));
      const view = renderDetail();
      expect(screen.getByRole("button", { name: "Archive" })).toBeTruthy();
      expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Cancel event" })).toBeNull();
      view.unmount();
    }
  });

  it("archived event shows no actions", () => {
    mocks.useEvent.mockReturnValue(detailResult(makeEvent({ status: "archived" })));
    renderDetail();
    expect(screen.queryByRole("button", { name: "Archive" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
  });

  it("shows participants and attendance links per permission", () => {
    access(["registrations.view", "attendance.scan"]);
    mocks.useEvent.mockReturnValue(detailResult(makeEvent()));
    renderDetail();
    expect(screen.getByRole("link", { name: "Participants" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Attendance" })).toBeTruthy();
  });

  it("hides participants and attendance links without permission", () => {
    access([]);
    mocks.useEvent.mockReturnValue(detailResult(makeEvent()));
    renderDetail();
    expect(screen.queryByRole("link", { name: "Participants" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Attendance" })).toBeNull();
  });
});

describe("cancel dialog reason limits", () => {
  function openDialog() {
    mocks.useEvent.mockReturnValue(detailResult(makeEvent({ status: "published" })));
    renderDetail();
    fireEvent.click(screen.getByRole("button", { name: "Cancel event" }));
    const dialog = screen.getByRole("alertdialog");
    const confirm = Array.from(dialog.querySelectorAll("button")).find(
      (b) => b.textContent === "Cancel event",
    ) as HTMLButtonElement;
    return { reason: screen.getByLabelText("Reason for cancelling"), confirm };
  }

  it("rejects a reason shorter than 3 characters", () => {
    const { reason, confirm } = openDialog();
    fireEvent.change(reason, { target: { value: "  ab  " } });
    fireEvent.click(confirm);
    expect(mocks.mutate).not.toHaveBeenCalled();
    expect(reason.getAttribute("aria-invalid")).toBe("true");
  });

  it("limits the reason to 500 characters", () => {
    const { reason } = openDialog();
    expect(reason.getAttribute("maxlength")).toBe("500");
  });

  it("submits a trimmed 3 character reason", async () => {
    const { reason, confirm } = openDialog();
    fireEvent.change(reason, { target: { value: " abc " } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mocks.mutate).toHaveBeenCalledTimes(1));
    expect(mocks.mutate.mock.calls[0]?.[0]).toEqual({ action: "cancel", reason: "abc" });
  });

  it("submits a 500 character reason", async () => {
    const { reason, confirm } = openDialog();
    const text = "x".repeat(500);
    fireEvent.change(reason, { target: { value: text } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mocks.mutate).toHaveBeenCalledTimes(1));
    expect(mocks.mutate.mock.calls[0]?.[0]).toEqual({ action: "cancel", reason: text });
  });
});
