export const AUTH_MESSAGE_KEYS = [
  "generic_sign_in",
  "generic_sign_up",
  "weak_password",
  "invalid_email",
  "service_unavailable",
  "rate_limited",
  "link_invalid",
] as const;

export type AuthMessageKey = (typeof AUTH_MESSAGE_KEYS)[number];

/** Normalized error kind produced by the auth client. Never carries provider text. */
export type AuthErrorKind =
  | "invalid_credentials"
  | "email_not_confirmed"
  | "user_exists"
  | "weak_password"
  | "invalid_email"
  | "rate_limited"
  | "network"
  | "server"
  | "link_invalid"
  | "unknown";

export type AuthErrorContext = "sign_in" | "sign_up" | "reset_request" | "reset_update" | "verify";

export interface AuthMessage {
  key: AuthMessageKey;
  text: string;
}

const MESSAGE_TEXT: Record<AuthMessageKey, string> = {
  generic_sign_in: "We could not sign you in. Check your email and password and try again.",
  generic_sign_up: "We could not create the account. Check your details and try again.",
  weak_password: "Choose a password of 12 to 72 characters.",
  invalid_email: "Enter a valid email address.",
  service_unavailable: "The service is unavailable right now. Try again in a moment.",
  rate_limited: "Too many attempts. Wait a moment and try again.",
  link_invalid: "This link is invalid or has expired. Request a new one.",
};

function message(key: AuthMessageKey): AuthMessage {
  return { key, text: MESSAGE_TEXT[key] };
}

/**
 * Maps a normalized error kind to a fixed message. Account-existence and credential
 * details are never revealed, and no input text is echoed.
 */
export function mapAuthError(kind: AuthErrorKind, context: AuthErrorContext): AuthMessage {
  switch (kind) {
    case "rate_limited":
      return message("rate_limited");
    case "network":
    case "server":
      return message("service_unavailable");
    case "weak_password":
      return message("weak_password");
    case "invalid_email":
      return message("invalid_email");
    case "link_invalid":
      return message("link_invalid");
    default:
      break;
  }
  switch (context) {
    case "sign_up":
      return message("generic_sign_up");
    case "reset_update":
    case "verify":
      return message("link_invalid");
    case "reset_request":
      return message("service_unavailable");
    default:
      return message("generic_sign_in");
  }
}
