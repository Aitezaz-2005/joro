import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MyRegistration } from "@/lib/api/events";

const TOKEN = "opaque-ticket-token-XYZ789";

const mocks = vi.hoisted(() => ({
  query: {} as Record<string, unknown>,
  mutate: vi.fn(),
  reset: vi.fn(),
  issued: "" as string,
}));

vi.mock("qrcode.react", () => ({
  QRCodeSVG: ({ value }: { value: string }) => <svg data-testid="qr" data-value={value} />,
}));
vi.mock("@/lib/api/events", () => ({
  useMyRegistrations: () => mocks.query,
  useIssueTicket: () => ({
    mutate: (id: string, opts: { onSuccess: (r: { ticket_token: string }) => void }) => {
      mocks.mutate(id);
      opts.onSuccess({ ticket_token: mocks.issued });
    },
    reset: mocks.reset,
    isPending: false,
    isError: false,
    error: null,
  }),
}));

import { MyTicketsRoute } from "./my-tickets";

function reg(overrides: Partial<MyRegistration> = {}): MyRegistration {
  return {
    id: "reg-1",
    event_id: "evt-1",
    event_title: "Spring Meetup",
    starts_at: "2030-05-01T10:00:00Z",
    organization_id: "org-1",
    organization_name: "Chess Club",
    status: "confirmed",
    registration_state: null,
    timing_state: null,
    ...overrides,
  };
}

function setItems(items: MyRegistration[]) {
  mocks.query = {
    isPending: false,
    isError: false,
    data: { items, next_cursor: null },
    refetch: vi.fn(),
  };
}

beforeEach(() => {
  mocks.issued = TOKEN;
  mocks.mutate.mockClear();
  mocks.reset.mockClear();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

describe("MyTicketsRoute", () => {
  it("shows no QR and no ticket button for a pending_payment row", () => {
    setItems([reg({ status: "pending_payment" })]);
    render(<MyTicketsRoute />);
    expect(screen.getByText("Spring Meetup")).toBeTruthy();
    expect(screen.queryByTestId("qr")).toBeNull();
    expect(screen.queryByRole("button", { name: "Show ticket" })).toBeNull();
  });

  it("renders the empty state", () => {
    setItems([]);
    render(<MyTicketsRoute />);
    expect(screen.getByTestId("my-tickets-empty")).toBeTruthy();
  });

  it("encodes the token in the QR and keeps it out of storage, cookies and console", () => {
    const spies = (["log", "info", "warn", "error", "debug"] as const).map((m) =>
      vi.spyOn(console, m).mockImplementation(() => undefined),
    );
    setItems([reg()]);
    render(<MyTicketsRoute />);
    expect(screen.queryByTestId("qr")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Show ticket" }));

    expect(mocks.mutate).toHaveBeenCalledWith("reg-1");
    expect(screen.getByTestId("qr").getAttribute("data-value")).toBe(TOKEN);
    expect(JSON.stringify({ ...localStorage })).not.toContain(TOKEN);
    expect(JSON.stringify({ ...sessionStorage })).not.toContain(TOKEN);
    expect(document.cookie).not.toContain(TOKEN);
    for (const spy of spies) expect(spy).not.toHaveBeenCalled();
  });

  it("discards the token when the ticket is hidden", () => {
    setItems([reg()]);
    render(<MyTicketsRoute />);
    fireEvent.click(screen.getByRole("button", { name: "Show ticket" }));
    fireEvent.click(screen.getByRole("button", { name: "Hide ticket" }));

    expect(screen.queryByTestId("qr")).toBeNull();
    expect(document.body.innerHTML).not.toContain(TOKEN);
    expect(mocks.reset).toHaveBeenCalled();
  });

  it("discards the token when the view unmounts", () => {
    setItems([reg()]);
    const { unmount } = render(<MyTicketsRoute />);
    fireEvent.click(screen.getByRole("button", { name: "Show ticket" }));
    unmount();
    expect(document.body.innerHTML).not.toContain(TOKEN);
  });
});
