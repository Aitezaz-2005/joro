import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import type { Participant } from "@/lib/api/events";

const mocks = vi.hoisted(() => ({ useEventRegistrations: vi.fn() }));

vi.mock("@/lib/api/events", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/events")>();
  return { ...actual, useEventRegistrations: mocks.useEventRegistrations };
});

import { EventRegistrationsRoute } from "./event-registrations";

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const EVENT = "e1";

function participant(n: number, overrides: Partial<Participant> = {}): Participant {
  return {
    registration_id: `r${n}`,
    display_name: `Member ${n}`,
    ticket_type_name: "General",
    status: "confirmed",
    registered_at: "2030-01-01T10:00:00Z",
    ...overrides,
  };
}

function ok(items: Participant[], next_cursor: string | null = null) {
  return {
    isPending: false,
    isError: false,
    error: null,
    data: { items, next_cursor },
    refetch: vi.fn(),
  };
}

function renderRoute() {
  return render(
    <MemoryRouter initialEntries={[`/organizations/${ORG}/events/${EVENT}/registrations`]}>
      <Routes>
        <Route
          path="/organizations/:organizationId/events/:eventId/registrations"
          element={<EventRegistrationsRoute />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

function lastParams() {
  const calls = mocks.useEventRegistrations.mock.calls;
  return calls[calls.length - 1]![2] as {
    limit?: number;
    cursor?: string;
    status?: string;
  };
}

beforeEach(() => {
  mocks.useEventRegistrations.mockReset();
});

describe("EventRegistrationsRoute", () => {
  it("renders participant rows with name, ticket type and status", () => {
    mocks.useEventRegistrations.mockReturnValue(
      ok([participant(1), participant(2, { status: "pending_payment" })]),
    );
    renderRoute();
    const list = screen.getByTestId("participant-list");
    expect(list.querySelectorAll("li")).toHaveLength(2);
    expect(list.textContent).toContain("Member 1");
    expect(list.textContent).toContain("Member 2");
    expect(list.textContent).toContain("General");
    expect(screen.queryByRole("navigation", { name: "Pagination" })).toBeNull();
    expect(mocks.useEventRegistrations.mock.calls[0]![0]).toBe(ORG);
    expect(mocks.useEventRegistrations.mock.calls[0]![1]).toBe(EVENT);
  });

  it("does not render email, token or secret fields", () => {
    const withExtras = {
      ...participant(1),
      email: "private@example.com",
      ticket_token: "secret-token-value",
      proof_url: "https://example.com/proof",
    } as Participant;
    mocks.useEventRegistrations.mockReturnValue(ok([withExtras]));
    const { container } = renderRoute();
    const text = container.textContent ?? "";
    expect(text).not.toContain("private@example.com");
    expect(text).not.toContain("secret-token-value");
    expect(text).not.toContain("example.com/proof");
    expect(text).not.toContain("@");
  });

  it("paginates with cursors via Next and Previous", () => {
    mocks.useEventRegistrations.mockImplementation(
      (_org: string, _event: string, params: { cursor?: string }) =>
        params.cursor ? ok([participant(2)], null) : ok([participant(1)], "cur2"),
    );
    renderRoute();
    expect(lastParams().cursor).toBeUndefined();
    expect(lastParams().limit).toBe(20);
    const prev = screen.getByRole("button", { name: "Previous" }) as HTMLButtonElement;
    const next = screen.getByRole("button", { name: "Next" }) as HTMLButtonElement;
    expect(prev.disabled).toBe(true);
    expect(next.disabled).toBe(false);

    fireEvent.click(next);
    expect(lastParams().cursor).toBe("cur2");
    expect(screen.getByText("Page 2")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Next" }) as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    expect(lastParams().cursor).toBeUndefined();
    expect(screen.getByText("Page 1")).toBeTruthy();
  });

  it("passes the status filter and resets to the first page", () => {
    mocks.useEventRegistrations.mockReturnValue(ok([participant(1)], "cur2"));
    renderRoute();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(lastParams().cursor).toBe("cur2");
    fireEvent.click(screen.getByText("Cancelled"));
    expect(lastParams().status).toBe("cancelled");
    expect(lastParams().cursor).toBeUndefined();
  });

  it("shows a loading state while pending", () => {
    mocks.useEventRegistrations.mockReturnValue({
      isPending: true,
      isError: false,
      error: null,
      data: undefined,
      refetch: vi.fn(),
    });
    renderRoute();
    expect(screen.getByText("Loading participants…")).toBeTruthy();
    expect(screen.queryByTestId("participant-list")).toBeNull();
  });

  it("shows an empty state when nobody registered", () => {
    mocks.useEventRegistrations.mockReturnValue(ok([]));
    renderRoute();
    expect(screen.getByTestId("registrations-empty")).toBeTruthy();
    expect(screen.getByText("No one has registered yet.")).toBeTruthy();
  });

  it("shows a filtered empty state with a clear-filter action", () => {
    mocks.useEventRegistrations.mockReturnValue(ok([]));
    renderRoute();
    fireEvent.click(screen.getByText("Rejected"));
    expect(screen.getByText("No registrations match this filter.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear filter" }));
    expect(lastParams().status).toBeUndefined();
  });

  it("shows an error state with retry", () => {
    const refetch = vi.fn();
    mocks.useEventRegistrations.mockReturnValue({
      isPending: false,
      isError: true,
      error: new ApiError({ status: 500, code: "x", message: "x" }),
      data: undefined,
      refetch,
    });
    renderRoute();
    expect(screen.getByTestId("registrations-error")).toBeTruthy();
    expect(screen.queryByTestId("registrations-denied")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /retry|try again/i }));
    expect(refetch).toHaveBeenCalled();
  });

  it("shows permission-denied on 403 and no participant data", () => {
    mocks.useEventRegistrations.mockReturnValue({
      isPending: false,
      isError: true,
      error: new ApiError({ status: 403, code: "x", message: "x" }),
      data: undefined,
      refetch: vi.fn(),
    });
    renderRoute();
    expect(screen.getByTestId("registrations-denied")).toBeTruthy();
    expect(screen.queryByTestId("participant-list")).toBeNull();
  });
});
