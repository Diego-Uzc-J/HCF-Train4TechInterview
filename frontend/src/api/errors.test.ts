import { describe, expect, it } from "vitest";

import { ApiError, errorFromResponse, parseRetryAfter, userMessage, type ApiErrorKind } from "./errors";

const gateway = { message: "Missing Authentication Token" };
const detail = (text: string) => ({ detail: text });

describe("errorFromResponse", () => {
  it.each<[string, number, unknown, string | null, ApiErrorKind]>([
    ["403 de API Gateway sin firma", 403, gateway, null, "unauthenticated"],
    ["403 de API Gateway con firma inválida", 403, { message: "The request signature we calculated..." }, null, "unauthenticated"],
    ["403 de la aplicación con Retry-After: bloqueo", 403, detail("Acceso temporalmente restringido."), "3598", "blocked"],
    ["403 de la aplicación sin Retry-After", 403, detail("Acceso denegado"), null, "forbidden"],
    ["400 del guardrail", 400, detail("No se puede procesar ese mensaje."), null, "guardrail"],
    ["404", 404, detail("Sesión no encontrada"), null, "not_found"],
    ["409", 409, detail("La sesión no admite esta operación"), null, "conflict"],
    ["422 de validación propia", 422, detail("La respuesta supera el máximo"), null, "validation"],
    ["422 de FastAPI (lista)", 422, { detail: [{ loc: ["body", "answer"], msg: "x" }] }, null, "validation"],
    ["429 de la aplicación", 429, detail("Has alcanzado el límite de uso."), "1800", "rate_limited"],
    ["429 de API Gateway", 429, { message: "Too Many Requests" }, null, "rate_limited"],
    ["502", 502, detail("No se pudo generar la respuesta."), null, "model"],
    ["500", 500, null, null, "server"],
    ["504", 504, { message: "Endpoint request timed out" }, null, "server"],
    ["418", 418, null, null, "unknown"],
  ])("%s", (_name, status, body, retryAfter, kind) => {
    const error = errorFromResponse(status, body, retryAfter);
    expect(error.kind).toBe(kind);
    expect(error.status).toBe(status);
    expect(error).toBeInstanceOf(ApiError);
  });

  it("distingue las dos formas de 403 aunque el cuerpo tenga ambos campos", () => {
    expect(errorFromResponse(403, { message: "x", detail: "y" }, null).kind).toBe("forbidden");
  });

  it("conserva Retry-After en los bloqueos y los límites", () => {
    expect(errorFromResponse(403, detail("x"), "3598").retryAfter).toBe(3598);
    expect(errorFromResponse(429, detail("x"), "42").retryAfter).toBe(42);
  });

  it("un cuerpo ausente o no JSON no rompe la clasificación", () => {
    expect(errorFromResponse(403, null, null).kind).toBe("forbidden");
    expect(errorFromResponse(429, "texto", null).kind).toBe("rate_limited");
  });

  it("solo el bloqueo y el límite de uso son restricciones", () => {
    expect(errorFromResponse(403, detail("x"), "10").isRestriction).toBe(true);
    expect(errorFromResponse(429, detail("x"), "10").isRestriction).toBe(true);
    expect(errorFromResponse(400, detail("x"), null).isRestriction).toBe(false);
    expect(errorFromResponse(502, detail("x"), null).isRestriction).toBe(false);
    expect(errorFromResponse(403, gateway, null).isRestriction).toBe(false);
  });

  it("el mensaje es siempre el nuestro, nunca el texto del servidor", () => {
    const error = errorFromResponse(400, detail("texto interno con categorías PROMPT_ATTACK"), null);
    expect(error.message).toBe(userMessage("guardrail"));
    expect(error.message).not.toContain("PROMPT_ATTACK");
  });
});

describe("parseRetryAfter", () => {
  it.each<[string | null, number | null]>([
    ["120", 120],
    ["1", 1],
    ["0.4", 1],
    ["0", null],
    ["-5", null],
    ["abc", null],
    ["", null],
    [null, null],
  ])("%j -> %j", (value, expected) => {
    expect(parseRetryAfter(value)).toBe(expected);
  });
});

describe("mensajes", () => {
  it("todos los tipos de error tienen un mensaje en español no vacío", () => {
    const kinds: ApiErrorKind[] = [
      "unauthenticated", "forbidden", "blocked", "guardrail", "validation", "not_found", "conflict",
      "rate_limited", "model", "server", "network", "timeout", "unknown",
    ];
    for (const kind of kinds) {
      expect(userMessage(kind).length).toBeGreaterThan(10);
    }
    expect(new Set(kinds.map(userMessage)).size).toBe(kinds.length);
  });
});
