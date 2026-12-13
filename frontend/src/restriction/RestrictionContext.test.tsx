import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { ApiError } from "../api/errors";
import { RestrictionBanner } from "../components/RestrictionBanner";
import { DEFAULT_RESTRICTION_SECONDS, RestrictionProvider, useRestriction } from "./RestrictionContext";

let clock = 1_000_000;
const now = () => clock;
let latest: ReturnType<typeof useRestriction>;

function Probe() {
  latest = useRestriction();
  return <RestrictionBanner />;
}

function advance(ms: number) {
  clock += ms;
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

beforeEach(() => {
  clock = 1_000_000;
  vi.useFakeTimers();
});
afterEach(() => vi.useRealTimers());

const mount = () =>
  render(
    <RestrictionProvider now={now}>
      <Probe />
    </RestrictionProvider>,
  );

describe("estabilidad de report", () => {
  it("report y clear no cambian de identidad al re-renderizar (evita bucles en los efectos que dependen de ellos)", () => {
    // Sin la propiedad `now`, usa el reloj del sistema por defecto.
    const seen: unknown[] = [];
    function Capture() {
      const { report, clear } = useRestriction();
      seen.push(report, clear);
      return null;
    }
    const view = render(
      <RestrictionProvider>
        <Capture />
      </RestrictionProvider>,
    );
    act(() => latest?.clear?.());
    view.rerender(
      <RestrictionProvider>
        <Capture />
      </RestrictionProvider>,
    );
    expect(seen.length).toBeGreaterThanOrEqual(4);
    expect(new Set(seen.filter((_, i) => i % 2 === 0)).size).toBe(1); // report
    expect(new Set(seen.filter((_, i) => i % 2 === 1)).size).toBe(1); // clear
  });
});

describe("RestrictionProvider", () => {
  it("no hay restricción al empezar y no se muestra ningún aviso", () => {
    mount();
    expect(latest.restriction).toBeNull();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("un bloqueo activa la restricción con el tiempo indicado por el servidor", () => {
    mount();
    act(() => latest.report(new ApiError("blocked", 403, 3598)));
    expect(latest.restriction).toEqual({ kind: "blocked", remainingSeconds: 3598 });
    expect(screen.getByRole("alert")).toHaveTextContent("Tu acceso está restringido temporalmente");
    expect(screen.getByTestId("restriction-countdown")).toHaveTextContent("59 min 58 s");
  });

  it("un límite de uso activa la restricción con su propio texto", () => {
    mount();
    act(() => latest.report(new ApiError("rate_limited", 429, 125)));
    expect(latest.restriction?.kind).toBe("rate_limited");
    expect(screen.getByRole("alert")).toHaveTextContent("Has alcanzado el límite de uso por hora");
    expect(screen.getByTestId("restriction-countdown")).toHaveTextContent("2 min 05 s");
  });

  it("la cuenta atrás baja cada segundo", () => {
    mount();
    act(() => latest.report(new ApiError("rate_limited", 429, 90)));
    advance(1000);
    expect(screen.getByTestId("restriction-countdown")).toHaveTextContent("1 min 29 s");
    advance(29_000);
    expect(screen.getByTestId("restriction-countdown")).toHaveTextContent("1 min 00 s");
  });

  it("se levanta sola al terminar el tiempo", () => {
    mount();
    act(() => latest.report(new ApiError("blocked", 403, 3)));
    advance(2000);
    expect(latest.restriction).not.toBeNull();
    advance(1000);
    expect(latest.restriction).toBeNull();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("si el servidor no indica el tiempo, usa un valor por defecto", () => {
    mount();
    act(() => latest.report(new ApiError("rate_limited", 429, null)));
    expect(latest.restriction?.remainingSeconds).toBe(DEFAULT_RESTRICTION_SECONDS);
  });

  it("ignora los errores que no son restricciones", () => {
    mount();
    for (const kind of ["guardrail", "model", "network", "conflict", "unauthenticated"] as const) {
      act(() => latest.report(new ApiError(kind, 400)));
    }
    expect(latest.restriction).toBeNull();
  });

  it("una restricción nueva sustituye a la anterior", () => {
    mount();
    act(() => latest.report(new ApiError("rate_limited", 429, 30)));
    act(() => latest.report(new ApiError("blocked", 403, 600)));
    expect(latest.restriction).toEqual({ kind: "blocked", remainingSeconds: 600 });
  });

  it("clear la levanta antes de tiempo", () => {
    mount();
    act(() => latest.report(new ApiError("blocked", 403, 600)));
    act(() => latest.clear());
    expect(latest.restriction).toBeNull();
  });

  it("la cuenta atrás no se anuncia a los lectores de pantalla cada segundo", () => {
    mount();
    act(() => latest.report(new ApiError("blocked", 403, 60)));
    expect(screen.getByTestId("restriction-countdown")).toHaveAttribute("aria-live", "off");
  });
});
