import { createContext, useContext, useMemo, type ReactNode } from "react";

import { useSession } from "@/lib/queries";
import type { Session } from "@/lib/types";

export interface SessionContextValue {
  session: Session | null;
  isLoading: boolean;
  error: unknown;
  refetch: () => void;
}

export const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const query = useSession();
  const { data, isPending, error, refetch } = query;

  const value = useMemo<SessionContextValue>(
    () => ({
      session: data ?? null,
      isLoading: isPending,
      error,
      refetch: () => {
        void refetch();
      },
    }),
    [data, isPending, error, refetch],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSessionContext(): SessionContextValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSessionContext must be used inside SessionProvider");
  return value;
}
