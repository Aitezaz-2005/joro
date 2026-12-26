import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RateLimitedError, apiFetch, configureApiFetch } from "./client";

const BASE = "http://api.test/api/v1";

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function envelope(code: string, status: number, headers = {}) {
  return json({ error: { code, message: "x", request_id: "r" } }, status, headers);
}

function authOf(call: unknown[]): string | undefined {
  return ((call[1] as RequestInit).headers as Record<string, string>)["Authorization"];
}

describe("apiFetch", () => {
  const refresh = vi.fn();
  const signOut = vi.fn();
  const getToken = vi.fn();
  const fetchFn = vi.fn();

  beforeEach(() => {
    for (const m of [refresh, signOut, getToken, fetchFn]) m.mockReset();
    getToken.mockResolvedValue("old-token");
    signOut.mockResolvedValue(undefined);
    configureApiFetch({
      apiBase: async () => BASE,
      getToken,
      refresh,
      signOut,
      fetch: fetchFn as unknown as typeof fetch,
    });
  });

  afterEach(() => {
    configureApiFetch();
  });

  it("attaches the bearer token to API requests", async () => {
    fetchFn.mockResolvedValue(json({ ok: true }));
    await apiFetch("/me");
    expect(fetchFn.mock.calls[0]?.[0]).toBe(`${BASE}/me`);
    expect(authOf(fetchFn.mock.calls[0] as unknown[])).toBe("Bearer old-token");
  });

  it("refreshes once and retries once on 401", async () => {
    refresh.mockResolvedValue("new-token");
    fetchFn.mockResolvedValueOnce(envelope("unauthenticated", 401));
    fetchFn.mockResolvedValueOnce(json({ ok: true }));
    await expect(apiFetch("/me")).resolves.toEqual({ ok: true });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(fetchFn).toHaveBeenCalledTimes(2);
    expect(authOf(fetchFn.mock.calls[1] as unknown[])).toBe("Bearer new-token");
    expect(signOut).not.toHaveBeenCalled();
  });

  it("signs out when the retry is also 401, without a third request", async () => {
    refresh.mockResolvedValue("new-token");
    fetchFn.mockImplementation(async () => envelope("unauthenticated", 401));
    await expect(apiFetch("/me")).rejects.toMatchObject({ status: 401 });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(fetchFn).toHaveBeenCalledTimes(2);
    expect(signOut).toHaveBeenCalledTimes(1);
  });

  it("signs out when refresh fails", async () => {
    refresh.mockResolvedValue(null);
    fetchFn.mockResolvedValue(envelope("unauthenticated", 401));
    await expect(apiFetch("/me")).rejects.toMatchObject({ status: 401 });
    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(signOut).toHaveBeenCalledTimes(1);
  });

  it("signs out on 403 account_disabled", async () => {
    fetchFn.mockResolvedValue(envelope("account_disabled", 403));
    await expect(apiFetch("/me")).rejects.toMatchObject({ status: 403, code: "account_disabled" });
    expect(signOut).toHaveBeenCalledTimes(1);
    expect(refresh).not.toHaveBeenCalled();
  });

  it("throws RateLimitedError with Retry-After on 429", async () => {
    fetchFn.mockResolvedValue(envelope("rate_limited", 429, { "Retry-After": "7" }));
    const error = await apiFetch("/me").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(RateLimitedError);
    expect((error as RateLimitedError).retryAfterSeconds).toBe(7);
    expect(refresh).not.toHaveBeenCalled();
  });

  it("reports a missing Retry-After as null", async () => {
    fetchFn.mockResolvedValue(envelope("rate_limited", 429));
    const error = (await apiFetch("/me").catch((e: unknown) => e)) as RateLimitedError;
    expect(error.retryAfterSeconds).toBeNull();
  });
});
