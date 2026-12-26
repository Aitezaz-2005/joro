import {
  createClient,
  isAuthApiError,
  isAuthRetryableFetchError,
  type AuthChangeEvent,
  type Session,
  type SupabaseClient,
} from "@supabase/supabase-js";

import { env } from "@/lib/env";

import type { AuthErrorKind } from "./errors";

export type { AuthChangeEvent, Session };

/** Result of an auth operation. The failure branch carries only a normalized kind, never provider text. */
export type AuthResult<T = void> = { ok: true; data: T } | { ok: false; kind: AuthErrorKind };

let client: SupabaseClient | undefined;

/** Lazily creates the single supabase-js client using the public anon key only. */
function getClient(): SupabaseClient {
  client ??= createClient(env.VITE_SUPABASE_URL, env.VITE_SUPABASE_ANON_KEY, {
    auth: {
      flowType: "pkce",
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: true,
    },
  });
  return client;
}

const CODE_KINDS: Record<string, AuthErrorKind> = {
  invalid_credentials: "invalid_credentials",
  email_not_confirmed: "email_not_confirmed",
  user_already_exists: "user_exists",
  email_exists: "user_exists",
  weak_password: "weak_password",
  email_address_invalid: "invalid_email",
  over_request_rate_limit: "rate_limited",
  over_email_send_rate_limit: "rate_limited",
  over_sms_send_rate_limit: "rate_limited",
  otp_expired: "link_invalid",
  flow_state_not_found: "link_invalid",
  flow_state_expired: "link_invalid",
  bad_code_verifier: "link_invalid",
  bad_jwt: "link_invalid",
  session_not_found: "link_invalid",
};

/** Maps any thrown or returned provider error to a closed kind. The error message is never read. */
export function normalizeAuthError(error: unknown): AuthErrorKind {
  if (isAuthRetryableFetchError(error)) {
    return "network";
  }
  if (isAuthApiError(error) || (typeof error === "object" && error !== null && "status" in error)) {
    const { code, status } = error as { code?: unknown; status?: unknown };
    if (typeof code === "string" && code in CODE_KINDS) {
      return CODE_KINDS[code] as AuthErrorKind;
    }
    if (status === 429) return "rate_limited";
    if (typeof status === "number" && status >= 500) return "server";
    if (status === 0) return "network";
    return "unknown";
  }
  if (error instanceof TypeError) {
    return "network";
  }
  return "unknown";
}

async function run<T>(op: () => Promise<{ data: T; error: unknown }>): Promise<AuthResult<T>> {
  try {
    const { data, error } = await op();
    if (error) {
      return { ok: false, kind: normalizeAuthError(error) };
    }
    return { ok: true, data };
  } catch (error) {
    return { ok: false, kind: normalizeAuthError(error) };
  }
}

export interface Credentials {
  email: string;
  password: string;
}

export function signUp({ email, password }: Credentials): Promise<AuthResult<Session | null>> {
  return run(async () => {
    const { data, error } = await getClient().auth.signUp({
      email,
      password,
      options: { emailRedirectTo: `${window.location.origin}/verify-email` },
    });
    return { data: data.session, error };
  });
}

export function signIn({ email, password }: Credentials): Promise<AuthResult<Session | null>> {
  return run(async () => {
    const { data, error } = await getClient().auth.signInWithPassword({ email, password });
    return { data: data.session, error };
  });
}

export async function signOut(): Promise<AuthResult> {
  const result = await run(async () => {
    const { error } = await getClient().auth.signOut();
    return { data: undefined, error };
  });
  if (!result.ok) {
    // Ensure the local session is gone even if the server call failed.
    await run(async () => {
      const { error } = await getClient().auth.signOut({ scope: "local" });
      return { data: undefined, error };
    });
  }
  return result;
}

export function resendConfirmation(email: string): Promise<AuthResult> {
  return run(async () => {
    const { error } = await getClient().auth.resend({
      type: "signup",
      email,
      options: { emailRedirectTo: `${window.location.origin}/verify-email` },
    });
    return { data: undefined, error };
  });
}

export function requestPasswordReset(email: string): Promise<AuthResult> {
  return run(async () => {
    const { error } = await getClient().auth.resetPasswordForEmail(email, {
      redirectTo: `${window.location.origin}/reset-password`,
    });
    return { data: undefined, error };
  });
}

export function updatePassword(password: string): Promise<AuthResult> {
  return run(async () => {
    const { error } = await getClient().auth.updateUser({ password });
    return { data: undefined, error };
  });
}

export function refreshSession(): Promise<AuthResult<Session | null>> {
  return run(async () => {
    const { data, error } = await getClient().auth.refreshSession();
    return { data: data.session, error };
  });
}

export function getSession(): Promise<AuthResult<Session | null>> {
  return run(async () => {
    const { data, error } = await getClient().auth.getSession();
    return { data: data.session, error };
  });
}

/** Subscribes to auth state changes. Returns an unsubscribe function. */
export function onAuthStateChange(
  callback: (event: AuthChangeEvent, session: Session | null) => void,
): () => void {
  const { data } = getClient().auth.onAuthStateChange((event, session) => {
    callback(event, session);
  });
  return () => data.subscription.unsubscribe();
}
