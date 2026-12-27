import { z } from "zod";
import type { ApiClient } from "./client";
import { ApiError } from "./errors";

export const healthLiveSchema = z.object({ status: z.literal("ok") });

export type HealthLive = z.infer<typeof healthLiveSchema>;

/** Calls `/health/live` on the client's base URL (server root, not `/api/v1`). */
export async function checkLiveness(client: ApiClient): Promise<HealthLive> {
  const body = await client.request<unknown>("/health/live");
  const parsed = healthLiveSchema.safeParse(body);
  if (!parsed.success) {
    throw new ApiError({
      status: 200,
      code: "unexpected_response",
      message: "The server returned an unexpected response.",
    });
  }
  return parsed.data;
}
