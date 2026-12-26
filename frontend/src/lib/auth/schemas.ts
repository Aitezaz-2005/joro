import { z } from "zod";

export const PASSWORD_MIN_CHARS = 12;
export const PASSWORD_MAX_CHARS = 72;
export const PASSWORD_MAX_BYTES = 72;
export const EMAIL_MAX_CHARS = 254;
export const DISPLAY_NAME_MAX_CODE_POINTS = 80;

const PASSWORD_MESSAGE = `Use ${PASSWORD_MIN_CHARS} to ${PASSWORD_MAX_CHARS} characters.`;
const CONTROL_CHARACTER = /\p{Cc}/u;
const utf8 = new TextEncoder();

const emailField = z
  .string()
  .trim()
  .min(1, "Enter your email address.")
  .max(EMAIL_MAX_CHARS, "Enter a valid email address.")
  .pipe(z.email("Enter a valid email address."));

/** New-password rule (D-4): 12 to 72 characters and at most 72 UTF-8 bytes (bcrypt limit). */
const newPasswordField = z
  .string()
  .min(PASSWORD_MIN_CHARS, PASSWORD_MESSAGE)
  .max(PASSWORD_MAX_CHARS, PASSWORD_MESSAGE)
  .refine((value) => utf8.encode(value).length <= PASSWORD_MAX_BYTES, PASSWORD_MESSAGE);

/** Mirrors the backend rule: trimmed, 1 to 80 code points, no Unicode Cc character. */
export const displayNameSchema = z
  .string()
  .trim()
  .refine((value) => value.length > 0, "Enter a display name.")
  .refine(
    (value) => [...value].length <= DISPLAY_NAME_MAX_CODE_POINTS,
    `Use at most ${DISPLAY_NAME_MAX_CODE_POINTS} characters.`,
  )
  .refine((value) => !CONTROL_CHARACTER.test(value), "Remove control characters.");

export const signUpSchema = z.object({
  email: emailField,
  password: newPasswordField,
});

/** Sign-in does not enforce the new-password rule, so older accounts can still sign in. */
export const signInSchema = z.object({
  email: emailField,
  password: z.string().min(1, "Enter your password.").max(1024, "Enter your password."),
});

export const forgotPasswordSchema = z.object({
  email: emailField,
});

export const resetPasswordSchema = z
  .object({
    password: newPasswordField,
    confirmPassword: z.string().min(1, "Confirm your password."),
  })
  .refine((value) => value.password === value.confirmPassword, {
    path: ["confirmPassword"],
    message: "Passwords do not match.",
  });

export type SignUpInput = z.infer<typeof signUpSchema>;
export type SignInInput = z.infer<typeof signInSchema>;
export type ForgotPasswordInput = z.infer<typeof forgotPasswordSchema>;
export type ResetPasswordInput = z.infer<typeof resetPasswordSchema>;
