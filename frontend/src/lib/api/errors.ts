import { z } from "zod";

const errorDetailSchema = z.object({
  loc: z.array(z.union([z.string(), z.number()])),
  msg: z.string(),
});

export const errorEnvelopeSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    request_id: z.string(),
    details: z.array(errorDetailSchema).nullish(),
  }),
});

export type ErrorDetail = z.infer<typeof errorDetailSchema>;
export type ErrorEnvelope = z.infer<typeof errorEnvelopeSchema>;

export type ApiErrorInit = {
  status: number;
  code: string;
  message: string;
  request_id?: string | null;
  details?: ErrorDetail[] | null;
};

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly request_id: string | null;
  readonly details: ErrorDetail[] | null;
  /** Remembers whether the source envelope carried a `details` key, so the round trip is exact. */
  readonly detailsKey: "absent" | "null" | "array";

  constructor(init: ApiErrorInit) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.request_id = init.request_id ?? null;
    this.details = init.details ?? null;
    this.detailsKey =
      init.details === undefined ? "absent" : init.details === null ? "null" : "array";
  }
}

/** Returns the envelope when `body` is a valid Error_Envelope, otherwise null. */
export function parseErrorEnvelope(body: unknown): ErrorEnvelope | null {
  const result = errorEnvelopeSchema.safeParse(body);
  return result.success ? result.data : null;
}

export function apiErrorFromEnvelope(status: number, env: ErrorEnvelope): ApiError {
  return new ApiError({
    status,
    code: env.error.code,
    message: env.error.message,
    request_id: env.error.request_id,
    details: env.error.details,
  });
}

export function envelopeFromApiError(err: ApiError): ErrorEnvelope {
  const error: ErrorEnvelope["error"] = {
    code: err.code,
    message: err.message,
    request_id: err.request_id ?? "",
  };
  if (err.detailsKey === "array") error.details = err.details;
  else if (err.detailsKey === "null") error.details = null;
  return { error };
}
