import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { RouterProvider } from "react-router";
import { axe } from "vitest-axe";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { configureApiFetch } from "@/lib/api/client";
import type { Me } from "@/lib/api/me";
import type { Session } from "@/lib/auth/auth-client";
import { createQueryClient } from "@/lib/query-client";
import { SessionProvider } from "@/lib/auth/session-store";
import { createTestRouter } from "@/router";

type AuthListener = (event: string, session: Session | null) => void;

const mocks = vi.hoisted(() => ({
  listeners: [] as Array<(event: string, session: unknown) => void>,
  getSession: vi.fn(),
  signIn: vi.fn(),
  signUp: vi.fn(),
  signOut: vi.fn(),
  resendConfirmation: vi.fn(),
  requestPasswordReset: vi.fn(),
  updatePassword: vi.fn(),
  refreshSession: vi.fn(),
}));

vi.mock("@/lib/auth/auth-client", () => ({
  getSession: mocks.getSession,
  signIn: mocks.signIn,
  signUp: mocks.signUp,
  signOut: mocks.signOut,
  resendConfirmation: mocks.resendConfirmation,
  requestPasswordReset: mocks.requestPasswordReset,
  updatePassword: mocks.updatePassword,
  refreshSession: mocks.refreshSession,
  onAuthStateChange: (cb: AuthListener) => {
    const listener = cb as (event: string, session: unknown) => void;
    mocks.listeners.push(listener);
    return () => {
      mocks.listeners.splice(mocks.listeners.indexOf(listener), 1);
    };
  },
}));

const EMAIL = "member@example.test";
const PASSWORD = "correct-horse-battery-1";
const TOKEN = "access-token-abc123";

function makeSession(verified: boolean): Session {
  return {
    access_token: TOKEN,
    refresh_token: "refresh-token-xyz789",
    expires_in: 3600,
    token_type: "bearer",
    user: {
      id: "11111111-1111-4111-8111-111111111111",
      email: EMAIL,
      email_confirmed_at: verified ? "2024-01-01T00:00:00Z" : undefined,
      app_metadata: {},
      user_metadata: {},
      aud: "authenticated",
      created_at: "2024-01-01T00:00:00Z",
    },
  } as Session;
}

function emit(event: string, session: Session | null) {
  act(() => {
    for (const l of [...mocks.listeners]) l(event, session);
  });
}

const baseMe: Me = {
  id: "11111111-1111-4111-8111-111111111111",
  email: EMAIL,
  email_verified: true,
  display_name: "Sam Member",
  deactivation_requested: false,
  created_at: "2024-01-01T00:00:00Z",
};

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function envelope(code: string, message: string, status: number, headers = {}) {
  return json({ error: { code, message, request_id: "req-1" } }, status, headers);
}

let queryClient: QueryClient;
let router: ReturnType<typeof createTestRouter>;
let apiFetchStub: ReturnType<typeof vi.fn>;
let currentMe: Me;

function renderApp(path: string, session: Session | null) {
  mocks.getSession.mockResolvedValue({ ok: true, data: session });
  router = createTestRouter([path]);
  return render(
    <QueryClientProvider client={queryClient}>
      <SessionProvider>
        <RouterProvider router={router} />
      </SessionProvider>
    </QueryClientProvider>,
  );
}

function typeInto(label: string | RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

const consoleSpies = () =>
  (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m));

beforeEach(() => {
  mocks.listeners.length = 0;
  for (const key of [
    "getSession",
    "signIn",
    "signUp",
    "signOut",
    "resendConfirmation",
    "requestPasswordReset",
    "updatePassword",
    "refreshSession",
  ] as const) {
    mocks[key].mockReset();
  }
  mocks.signOut.mockImplementation(() => {
    emit("SIGNED_OUT", null);
    return Promise.resolve({ ok: true, data: undefined });
  });
  queryClient = createQueryClient();
  currentMe = { ...baseMe };
  apiFetchStub = vi.fn(async (url: string, init?: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === "/api/v1/me" && (init?.method ?? "GET") === "GET") return json(currentMe);
    if (path === "/api/v1/me/deactivation-request") {
      currentMe = { ...currentMe, deactivation_requested: true };
      return json(currentMe);
    }
    return envelope("not_found", "Not found.", 404);
  });
  configureApiFetch({
    apiBase: async () => "http://api.test/api/v1",
    getToken: async () => TOKEN,
    refresh: async () => null,
    signOut: async () => undefined,
    fetch: apiFetchStub as unknown as typeof fetch,
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  configureApiFetch();
});

describe("sign-in screen", () => {
  it("shows field messages with aria-invalid and aria-describedby, and focuses the first invalid field", async () => {
    renderApp("/sign-in", null);
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    const email = await screen.findByLabelText("Email");
    expect(await screen.findByText("Enter your email address.")).toBeTruthy();
    expect(screen.getByText("Enter your password.")).toBeTruthy();
    expect(email.getAttribute("aria-invalid")).toBe("true");
    const describedBy = email.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy as string)?.textContent).toBe(
      "Enter your email address.",
    );
    await waitFor(() => expect(document.activeElement).toBe(email));
    expect(mocks.signIn).not.toHaveBeenCalled();
  });

  it("has no axe violations", async () => {
    const { container } = renderApp("/sign-in", null);
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    const results = await axe(container);
    expect(results.violations).toEqual([]);
  });

  it("disables the button and sets aria-busy while pending", async () => {
    let resolve: (v: unknown) => void = () => undefined;
    mocks.signIn.mockReturnValue(new Promise((r) => (resolve = r)));
    renderApp("/sign-in", null);
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    typeInto("Email", EMAIL);
    typeInto("Password", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    const pending = await screen.findByRole("button", { name: "Signing in…" });
    expect((pending as HTMLButtonElement).disabled).toBe(true);
    expect(pending.getAttribute("aria-busy")).toBe("true");

    resolve({ ok: false, kind: "invalid_credentials" });
    await screen.findByRole("button", { name: "Sign in" });
  });

  it.each(["invalid_credentials", "email_not_confirmed", "unknown"] as const)(
    "shows one generic message for %s",
    async (kind) => {
      mocks.signIn.mockResolvedValue({ ok: false, kind });
      renderApp("/sign-in", null);
      await screen.findByRole("heading", { name: "Sign in to Joro" });
      typeInto("Email", EMAIL);
      typeInto("Password", PASSWORD);
      fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
      const text = "We could not sign you in. Check your email and password and try again.";
      expect(await screen.findByText(text)).toBeTruthy();
      expect(document.body.textContent).not.toContain(EMAIL);
    },
  );

  it("redirects to the return path after sign-in and ignores external return paths", async () => {
    mocks.signIn.mockImplementation(() => {
      emit("SIGNED_IN", makeSession(true));
      return Promise.resolve({ ok: true, data: makeSession(true) });
    });
    renderApp("/sign-in?next=%2Fprofile", null);
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    typeInto("Email", EMAIL);
    typeInto("Password", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/profile"));
  });

  it("falls back to /profile for an external return path", async () => {
    renderApp("/sign-in?next=%2F%2Fevil.example", makeSession(true));
    await waitFor(() => expect(router.state.location.pathname).toBe("/profile"));
    expect(router.state.location.search).toBe("");
  });
});

describe("sign-up screen", () => {
  it("shows the password rule message and a11y attributes", async () => {
    renderApp("/sign-up", null);
    await screen.findByRole("heading", { name: "Create your Joro account" });
    typeInto("Email", EMAIL);
    typeInto("Password", "short");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(
      await screen.findByText("Use 12 to 72 characters.", { selector: "p#password-error" }),
    ).toBeTruthy();
    const password = screen.getByLabelText("Password");
    expect(password.getAttribute("aria-invalid")).toBe("true");
    expect(password.getAttribute("aria-describedby")).toBe("password-hint password-error");
  });

  it("shows the same confirmation whether or not the email already exists", async () => {
    mocks.signUp.mockResolvedValue({ ok: false, kind: "user_exists" });
    renderApp("/sign-up", null);
    await screen.findByRole("heading", { name: "Create your Joro account" });
    typeInto("Email", EMAIL);
    typeInto("Password", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText(/If this email can be used/)).toBeTruthy();
  });

  it("shows a generic error for an unknown failure", async () => {
    mocks.signUp.mockResolvedValue({ ok: false, kind: "unknown" });
    renderApp("/sign-up", null);
    await screen.findByRole("heading", { name: "Create your Joro account" });
    typeInto("Email", EMAIL);
    typeInto("Password", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(
      await screen.findByText("We could not create the account. Check your details and try again."),
    ).toBeTruthy();
  });
});

describe("route guards", () => {
  it("redirects an unauthenticated visitor to sign-in with the return path", async () => {
    renderApp("/profile", null);
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    expect(router.state.location.pathname).toBe("/sign-in");
    expect(router.state.location.search).toBe("?next=%2Fprofile");
  });

  it("redirects a signed-in user away from sign-in", async () => {
    renderApp("/sign-in", makeSession(true));
    await screen.findByRole("heading", { name: "Profile" });
    expect(router.state.location.pathname).toBe("/profile");
  });
});

describe("invalid reset link", () => {
  it("shows the invalid-link message with a link to request a new one", async () => {
    renderApp("/reset-password", null);
    expect(await screen.findByText(/This link is not valid or has expired/)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Request a new link" });
    expect(link.getAttribute("href")).toBe("/forgot-password");
  });
});

describe("profile screen", () => {
  it("attaches the bearer token to the API request and shows the profile", async () => {
    renderApp("/profile", makeSession(true));
    expect(await screen.findByTestId("profile-display-name")).toBeTruthy();
    const call = (apiFetchStub.mock.calls as [string, RequestInit][]).find(
      ([url]) => url === "http://api.test/api/v1/me",
    ) as [string, RequestInit];
    expect(call).toBeDefined();
    expect((call[1].headers as Record<string, string>)["Authorization"]).toBe(`Bearer ${TOKEN}`);
  });

  it("clears the query cache on sign-out", async () => {
    queryClient.setQueryData(["other"], { secret: 1 });
    renderApp("/profile", makeSession(true));
    await screen.findByTestId("profile-display-name");
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    expect(queryClient.getQueryData(["other"])).toBeUndefined();
    expect(queryClient.getQueryCache().find({ queryKey: ["me"] })).toBeUndefined();
  });

  it("shows the verification notice and resend confirmation for an unverified user", async () => {
    mocks.resendConfirmation.mockResolvedValue({ ok: true, data: undefined });
    renderApp("/profile", makeSession(false));
    const notice = await screen.findByText("Verify your email");
    expect(notice).toBeTruthy();
    expect(screen.getByText(/Check your spam folder/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Resend confirmation email" }));
    expect(await screen.findByText(/we have sent a new one/)).toBeTruthy();
    expect(mocks.resendConfirmation).toHaveBeenCalledWith(EMAIL);
  });

  it("shows a rate-limit message when resend is rate limited", async () => {
    mocks.resendConfirmation.mockResolvedValue({ ok: false, kind: "rate_limited" });
    renderApp("/profile", makeSession(false));
    fireEvent.click(await screen.findByRole("button", { name: "Resend confirmation email" }));
    expect(await screen.findByText(/Too many attempts/)).toBeTruthy();
  });

  it("hides the verification notice for a verified user", async () => {
    renderApp("/profile", makeSession(true));
    await screen.findByTestId("profile-display-name");
    expect(screen.queryByText("Verify your email")).toBeNull();
  });

  it("confirms deactivation in a dialog and then shows the pending state", async () => {
    renderApp("/profile", makeSession(true));
    fireEvent.click(await screen.findByRole("button", { name: "Request account deactivation" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getByText("Request account deactivation?")).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Request deactivation" }));
    expect(await screen.findByTestId("deactivation-pending")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Request account deactivation" })).toBeNull();
    const post = apiFetchStub.mock.calls.find(
      (c) => (c[1] as RequestInit | undefined)?.method === "POST",
    );
    expect(post).toBeTruthy();
  });

  it("cancelling the dialog sends no request", async () => {
    renderApp("/profile", makeSession(true));
    fireEvent.click(await screen.findByRole("button", { name: "Request account deactivation" }));
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(apiFetchStub.mock.calls.some((c) => (c[1] as RequestInit)?.method === "POST")).toBe(
      false,
    );
  });

  it("handles 429 with a countdown from Retry-After using fake timers", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    apiFetchStub.mockImplementation(async (url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      if (path === "/api/v1/me" && (init?.method ?? "GET") === "GET") return json(currentMe);
      return envelope("rate_limited", "Too many requests.", 429, { "Retry-After": "3" });
    });
    renderApp("/profile", makeSession(true));
    await screen.findByTestId("profile-display-name");

    typeInto("Display name", "New Name");
    fireEvent.click(screen.getByRole("button", { name: "Save display name" }));

    expect(await screen.findByText("Too many requests. Try again in 3 seconds.")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Save display name" }) as HTMLButtonElement).disabled,
    ).toBe(true);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3500);
    });
    await waitFor(() => expect(screen.queryByText(/Too many requests/)).toBeNull());
    expect(
      (screen.getByRole("button", { name: "Save display name" }) as HTMLButtonElement).disabled,
    ).toBe(false);
  });

  it("shows 422 field messages from the API on the display name field", async () => {
    apiFetchStub.mockImplementation(async (url: string, init?: RequestInit) => {
      const path = new URL(url).pathname;
      if (path === "/api/v1/me" && (init?.method ?? "GET") === "GET") return json(currentMe);
      return json(
        {
          error: {
            code: "validation_error",
            message: "Invalid.",
            request_id: "r",
            details: [{ loc: ["body", "display_name"], msg: "Name is not allowed." }],
          },
        },
        422,
      );
    });
    renderApp("/profile", makeSession(true));
    await screen.findByTestId("profile-display-name");
    typeInto("Display name", "Other");
    fireEvent.click(screen.getByRole("button", { name: "Save display name" }));
    const message = await screen.findByText("Name is not allowed.");
    const input = screen.getByLabelText("Display name");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.getAttribute("aria-describedby")).toContain(message.id);
  });
});

describe("logging", () => {
  it("never logs a token, password, email, or session", async () => {
    const spies = consoleSpies();
    mocks.signIn.mockResolvedValue({ ok: false, kind: "invalid_credentials" });
    mocks.signUp.mockResolvedValue({ ok: false, kind: "unknown" });
    mocks.requestPasswordReset.mockResolvedValue({ ok: true, data: undefined });
    mocks.resendConfirmation.mockResolvedValue({ ok: true, data: undefined });

    renderApp("/sign-in", null);
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    typeInto("Email", EMAIL);
    typeInto("Password", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByText(/We could not sign you in/);

    act(() => void router.navigate("/sign-up"));
    await screen.findByRole("heading", { name: "Create your Joro account" });
    typeInto("Email", EMAIL);
    typeInto("Password", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await screen.findByText(/We could not create the account/);

    emit("SIGNED_IN", makeSession(false));
    act(() => void router.navigate("/profile"));
    fireEvent.click(await screen.findByRole("button", { name: "Resend confirmation email" }));
    await screen.findByText(/we have sent a new one/);
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await screen.findByRole("heading", { name: "Sign in to Joro" });

    const logged = spies.flatMap((s) => s.mock.calls.map((c) => JSON.stringify(c)));
    for (const secret of [TOKEN, "refresh-token-xyz789", PASSWORD, EMAIL]) {
      expect(logged.some((line) => line.includes(secret))).toBe(false);
    }
  });
});
