import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";

const mocks = vi.hoisted(() => ({
  useMyAccess: vi.fn(),
  useEventAttendance: vi.fn(),
  scanMutate: vi.fn(),
  manualMutate: vi.fn(),
  reverseMutate: vi.fn(),
  scannerStatus: { current: "scanning" as string },
}));

vi.mock("@/lib/api/events", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/events")>();
  return {
    ...actual,
    useEventAttendance: mocks.useEventAttendance,
    useScanCheckIn: () => ({ mutate: mocks.scanMutate, isPending: false }),
    useManualCheckIn: () => ({ mutate: mocks.manualMutate, isPending: false }),
    useReverseCheckIn: () => ({ mutate: mocks.reverseMutate, isPending: false }),
  };
});

vi.mock("@/lib/api/permissions", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/permissions")>();
  return { ...actual, useMyAccess: mocks.useMyAccess };
});

vi.mock("@/lib/events/use-qr-scanner", () => ({
  useQrScanner: () => ({ videoRef: { current: null }, status: mocks.scannerStatus.current }),
}));

import { EventAttendanceRoute } from "./event-attendance";

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";

function access(permissions: string[]) {
  mocks.useMyAccess.mockReturnValue({
    isPending: false,
    isError: false,
    error: null,
    data: { membership_id: "m1", is_owner: false, permissions },
    refetch: vi.fn(),
  });
}

function attendance() {
  mocks.useEventAttendance.mockReturnValue({
    isPending: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
    data: {
      confirmed_count: 7,
      checked_in_count: 3,
      not_checked_in_count: 4,
      next_cursor: null,
      items: [
        {
          registration_id: "r1",
          display_name: "Amna Khan",
          ticket_type_name: "General",
          status: "confirmed",
          check_in_id: null,
          checked_in_at: null,
          check_in_method: null,
        },
        {
          registration_id: "r2",
          display_name: "Bilal Raza",
          ticket_type_name: "General",
          status: "confirmed",
          check_in_id: "c2",
          checked_in_at: "2030-01-01T10:00:00Z",
          check_in_method: "qr",
        },
      ],
    },
  });
}

function renderRoute() {
  return render(
    <MemoryRouter initialEntries={[`/organizations/${ORG}/events/e1/attendance`]}>
      <Routes>
        <Route
          path="/organizations/:organizationId/events/:eventId/attendance"
          element={<EventAttendanceRoute />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

function failScanWith(code: string) {
  mocks.scanMutate.mockImplementation((_token: string, opts: { onError: (e: unknown) => void }) =>
    opts.onError(new ApiError({ status: 409, code, message: code })),
  );
}

function submitManual(token: string) {
  fireEvent.change(screen.getByLabelText("Ticket code"), { target: { value: token } });
  fireEvent.click(screen.getByRole("button", { name: "Check in" }));
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.scannerStatus.current = "scanning";
  attendance();
});

describe("EventAttendanceRoute", () => {
  it("shows the manual form with an explanation when the camera is denied", async () => {
    mocks.scannerStatus.current = "denied";
    access(["attendance.scan"]);
    renderRoute();
    expect(await screen.findByText(/Camera access was denied/)).toBeTruthy();
    await waitFor(() => expect(screen.getByText(/camera is not available/i)).toBeTruthy());
    expect(screen.getByLabelText("Ticket code")).toBeTruthy();
  });

  it("submits the manual token to the scan mutation", () => {
    access(["attendance.scan"]);
    renderRoute();
    submitManual("  tok-123  ");
    expect(mocks.scanMutate).toHaveBeenCalledTimes(1);
    expect(mocks.scanMutate.mock.calls[0]?.[0]).toBe("tok-123");
  });

  it("shows a success panel after a valid scan", () => {
    access(["attendance.scan"]);
    mocks.scanMutate.mockImplementation((_t: string, opts: { onSuccess: (r: unknown) => void }) =>
      opts.onSuccess({
        attendee_display_name: "Amna Khan",
        ticket_type_name: "General",
        checked_in_at: "2030-01-01T10:00:00Z",
      }),
    );
    renderRoute();
    submitManual("ok");
    expect(screen.getByTestId("scan-result-success").textContent).toContain("Amna Khan");
  });

  it.each([
    ["ticket_already_used", "Ticket already used"],
    ["ticket_not_found", "Ticket not recognised"],
    ["event_not_open_for_check_in", "Check-in is closed"],
  ])("shows a distinct panel for %s", (code, title) => {
    access(["attendance.scan"]);
    failScanWith(code);
    renderRoute();
    submitManual("bad");
    const panel = screen.getByTestId(`scan-result-${code}`);
    expect(panel.textContent).toContain(title);
  });

  it("shows no counts or list to a scan-only user", () => {
    access(["attendance.scan"]);
    renderRoute();
    expect(screen.queryByTestId("attendance-counts")).toBeNull();
    expect(screen.queryByTestId("attendance-list")).toBeNull();
    expect(mocks.useEventAttendance).not.toHaveBeenCalled();
  });

  it("shows counts to a viewer", () => {
    access(["attendance.view"]);
    renderRoute();
    expect(screen.getByTestId("attendance-counts").textContent).toContain("7");
    expect(screen.queryByLabelText("Ticket code")).toBeNull();
  });

  it("hides the reverse action without attendance.reverse", () => {
    access(["attendance.view", "attendance.scan"]);
    renderRoute();
    expect(screen.queryByRole("button", { name: /Reverse check-in of/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Mark Amna Khan as present" })).toBeTruthy();
  });

  it("requires a reason of 3 to 500 characters to reverse", async () => {
    access(["attendance.view", "attendance.reverse"]);
    renderRoute();
    fireEvent.click(screen.getByRole("button", { name: "Reverse check-in of Bilal Raza" }));

    const confirm = await screen.findByRole("button", { name: "Reverse check-in" });
    const reason = screen.getByLabelText("Reason for reversing") as HTMLTextAreaElement;
    expect(reason.maxLength).toBe(500);

    fireEvent.change(reason, { target: { value: "ab" } });
    fireEvent.click(confirm);
    expect(mocks.reverseMutate).not.toHaveBeenCalled();
    expect(reason.getAttribute("aria-invalid")).toBe("true");

    fireEvent.change(reason, { target: { value: "  wrong person  " } });
    fireEvent.click(confirm);
    expect(mocks.reverseMutate).toHaveBeenCalledTimes(1);
    expect(mocks.reverseMutate.mock.calls[0]?.[0]).toEqual({
      checkInId: "c2",
      reason: "wrong person",
    });
  });

  it("denies access without any attendance permission", () => {
    access([]);
    renderRoute();
    expect(screen.getByTestId("attendance-denied")).toBeTruthy();
  });
});
