import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { writeStored } from "../org/current-organization";
import { getSession, onAuthStateChange, type Session } from "./auth-client";

export type SessionStatus = "loading" | "authenticated" | "unauthenticated";

export interface SessionState {
  status: SessionStatus;
  session: Session | null;
  /** True when the signed-in user's email_confirmed_at is set. */
  emailVerified: boolean;
}

const SessionContext = createContext<SessionState | undefined>(undefined);

function toState(session: Session | null): SessionState {
  return {
    status: session ? "authenticated" : "unauthenticated",
    session,
    emailVerified: Boolean(session?.user.email_confirmed_at),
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
  });

  const lastUserId = useRef<string | null>(null);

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
      syncUser(session, event === "SIGNED_OUT");
      setState(toState(session));
    });

    // getSession waits for the PKCE code exchange, so the code is removed only afterwards.
    void getSession().then((result) => {
      if (active) {
        const next = result.ok ? result.data : null;
        syncUser(next, false);
        setState(toState(next));
      }
      stripCodeParam();
    });

    return () => {
      active = false;
      unsubscribe();
    };
  }, [queryClient]);

  const value = useMemo(() => state, [state]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionState {
  const value = useContext(SessionContext);
  if (!value) {
    throw new Error("useSession must be used inside SessionProvider");
  }
  return value;
}
