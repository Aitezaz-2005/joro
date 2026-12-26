import { describe, expect, it, vi } from "vitest";

import { ApiError } from "./errors";
import { createApiClient } from "./client";
import { checkLiveness } from "./health";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  it("maps a fetch failure to network_error with status 0", async () => {
    const fetchFn = vi.fn().mockRejectedValue(new TypeError("boom"));
    const client = createApiClient({ baseUrl: "http://api.test", fetch: fetchFn });
    const err = await client.request("/x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 0, code: "network_error" });
  });

  it("maps a timeout to network_error", async () => {
    const fetchFn = vi.fn(
      (_url: string, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted")));
        }),
    );
    const client = createApiClient({
      baseUrl: "http://api.test",
      fetch: fetchFn as unknown as typeof fetch,
    });
    const err = await client.request("/slow", { timeoutMs: 10 }).catch((e: unknown) => e);
    expect(err).toMatchObject({ status: 0, code: "network_error" });
  });
});

describe("checkLiveness", () => {
  it("calls /health/live and parses the body", async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({ status: "ok" }));
    const client = createApiClient({ baseUrl: "http://api.test/", fetch: fetchFn });
    await expect(checkLiveness(client)).resolves.toEqual({ status: "ok" });
    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(fetchFn.mock.calls[0]?.[0]).toBe("http://api.test/health/live");
  });

  it("rejects an unexpected body with unexpected_response", async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({ status: "nope" }));
    const client = createApiClient({ baseUrl: "http://api.test", fetch: fetchFn });
    await expect(checkLiveness(client)).rejects.toMatchObject({ code: "unexpected_response" });
  });
});
