import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import type { ApiError } from "../api/errors";

/** Si el servidor no indica cuánto esperar, se asume este tiempo (segundos). */
export const DEFAULT_RESTRICTION_SECONDS = 60;

export type RestrictionKind = "blocked" | "rate_limited";

interface Restriction {
  kind: RestrictionKind;
  /** Instante en que termina, en milisegundos desde la época. */
  until: number;
}

export interface ActiveRestriction {
  kind: RestrictionKind;
  remainingSeconds: number;
}

interface RestrictionContextValue {
  /** `null` si el usuario puede operar. */
  restriction: ActiveRestriction | null;
  report(error: ApiError): void;
  clear(): void;
}

const RestrictionContext = createContext<RestrictionContextValue | null>(null);

/** Reloj por defecto. Es una constante a propósito: un valor por defecto en línea sería una
 * función nueva en cada render, `report` cambiaría de identidad y cualquier efecto que dependa
 * de ella se repetiría sin parar. */
const systemNow = () => Date.now();

export function RestrictionProvider({
  children,
  now = systemNow,
}: {
  children: ReactNode;
  now?: () => number;
}) {
  const [restriction, setRestriction] = useState<Restriction | null>(null);
  const [tick, setTick] = useState(0);

  const report = useCallback(
    (error: ApiError) => {
      if (error.kind !== "blocked" && error.kind !== "rate_limited") {
        return;
      }
      const seconds = error.retryAfter ?? DEFAULT_RESTRICTION_SECONDS;
      setRestriction({ kind: error.kind, until: now() + seconds * 1000 });
    },
    [now],
  );

  const clear = useCallback(() => setRestriction(null), []);

  // Mientras hay una restricción, se actualiza cada segundo y se levanta sola al terminar.
  useEffect(() => {
    if (!restriction) {
      return;
    }
    const timer = setInterval(() => {
      if (now() >= restriction.until) {
        setRestriction(null);
      } else {
        setTick((value) => value + 1);
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [restriction, now]);

  const value = useMemo<RestrictionContextValue>(() => {
    const remaining = restriction ? Math.ceil((restriction.until - now()) / 1000) : 0;
    const active =
      restriction && remaining > 0 ? { kind: restriction.kind, remainingSeconds: remaining } : null;
    return { restriction: active, report, clear };
    // `tick` fuerza el recálculo del tiempo restante cada segundo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restriction, tick, report, clear, now]);

  return <RestrictionContext.Provider value={value}>{children}</RestrictionContext.Provider>;
}

export function useRestriction(): RestrictionContextValue {
  const value = useContext(RestrictionContext);
  if (!value) {
    throw new Error("useRestriction debe usarse dentro de RestrictionProvider");
  }
  return value;
}
