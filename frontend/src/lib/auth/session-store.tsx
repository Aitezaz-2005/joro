import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { writeStored } from "../org/current-organization";
import { getSession, onAuthStateChange, signOut as authSignOut, type Session } from "./auth-client";

export type SessionStatus = "loading" | "authenticated" | "unauthenticated";

export interface SessionState {
  status: SessionStatus;
  session: Session | null;
  /** True when the signed-in user's email_confirmed_at is set. */
  emailVerified: boolean;
  /**
   * The path the user pressed "Sign out" on, or null. The route guard sends that one page to a plain
   * `/sign-in` without a `next` path. A session that ends any other way (failed refresh, disabled
   * account) and any later deep link keep `next`.
   */
  signedOutFrom: string | null;
}

export interface SessionContextValue extends SessionState {
  /** Explicit sign-out from `fromPath` (spec 05b, Requirement 7.1). */
  signOut: (fromPath: string) => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | undefined>(undefined);

function toState(session: Session | null, signedOutFrom: string | null = null): SessionState {
  return {
    status: session ? "authenticated" : "unauthenticated",
    session,
    emailVerified: Boolean(session?.user.email_confirmed_at),
    signedOutFrom: session ? null : signedOutFrom,
  };
}

/** Removes the one-time `code` query parameter without adding a history entry. */
function stripCodeParam(): void {
  const url = new URL(window.location.href);
  if (!url.searchParams.has("code")) {
    return;
  }
  url.searchParams.delete("code");
  window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [state, setState] = useState<SessionState>({
    status: "loading",
    session: null,
    emailVerified: false,
    signedOutFrom: null,
  });

  const lastUserId = useRef<string | null>(null);
  /** Set just before an explicit sign-out, consumed by the next SIGNED_OUT event. */
  const explicitSignOut = useRef<string | null>(null);

  useEffect(() => {
    let active = true;

    /** Clears per-user client state when the signed-in user changes or signs out (Requirement 14.8). */
    const syncUser = (session: Session | null, signedOut: boolean) => {
      const previous = lastUserId.current;
      const next = session?.user.id ?? null;
      lastUserId.current = next;
      if (signedOut || (previous !== null && previous !== next)) {
        queryClient.clear();
        if (previous !== null) writeStored(previous, null);
      }
    };

    const unsubscribe = onAuthStateChange((event, session) => {
      if (!active) return;
      const signedOut = event === "SIGNED_OUT";
      syncUser(session, signedOut);
      const from = signedOut ? explicitSignOut.current : null;
      if (signedOut || session) explicitSignOut.current = null;
      setState(toState(session, from));
    });

    // getSession waits for the PKCE code exchange, so the code is removed only afterwards.
    void getSession().then((result) => {
      if (active) {
        const next = result.ok ? result.data : null;
        syncUser(next, false);
        setState((current) => toState(next, current.signedOutFrom));
      }
      stripCodeParam();
    });

    return () => {
      active = false;
      unsubscribe();
    };
  }, [queryClient]);

  const signOut = useCallback(async (fromPath: string) => {
    // The auth client always ends the local session (it falls back to a local sign-out), which
    // emits SIGNED_OUT. That event consumes this flag, whenever it arrives.
    explicitSignOut.current = fromPath;
    await authSignOut();
  }, []);

  const value = useMemo(() => ({ ...state, signOut }), [state, signOut]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionContextValue {
  const value = useContext(SessionContext);
  if (!value) {
    throw new Error("useSession must be used inside SessionProvider");
  }
  return value;
}
