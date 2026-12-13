import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import type { AuthService, AuthUser } from "./cognito";

type Status = "loading" | "signedOut" | "signedIn";

interface AuthContextValue {
  status: Status;
  user: AuthUser | null;
  service: AuthService;
  signIn(email: string, password: string): Promise<void>;
  signOut(): void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ service, children }: { service: AuthService; children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [user, setUser] = useState<AuthUser | null>(null);

  useEffect(() => {
    let cancelled = false;
    service.restore().then((restored) => {
      if (cancelled) {
        return;
      }
      setUser(restored);
      setStatus(restored ? "signedIn" : "signedOut");
    });
    return () => {
      cancelled = true;
    };
  }, [service]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const signedIn = await service.signIn(email, password);
      setUser(signedIn);
      setStatus("signedIn");
    },
    [service],
  );

  const signOut = useCallback(() => {
    service.signOut();
    setUser(null);
    setStatus("signedOut");
  }, [service]);

  const value = useMemo(
    () => ({ status, user, service, signIn, signOut }),
    [status, user, service, signIn, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) {
    throw new Error("useAuth debe usarse dentro de AuthProvider");
  }
  return value;
}
