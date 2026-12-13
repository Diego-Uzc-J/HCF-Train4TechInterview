/**
 * Errores de la API y su traducción a mensajes para la persona usuaria.
 *
 * El backend responde de dos formas distintas (ver memory.md, Task 7):
 *  - API Gateway: `{"message": "..."}` (sin firma, firma inválida, ruta no permitida).
 *  - La aplicación: `{"detail": "..."}` (bloqueo, límites, guardrail, validación...).
 */

export type ApiErrorKind =
  | "unauthenticated" // credenciales caducadas o ausentes (403 de API Gateway)
  | "forbidden" // 403 de la aplicación sin Retry-After
  | "blocked" // 403 de la aplicación con Retry-After: bloqueo temporal por intentos de inyección
  | "guardrail" // 400: el mensaje no se puede procesar
  | "validation" // 422
  | "not_found" // 404
  | "conflict" // 409: la sesión cambió de estado
  | "rate_limited" // 429
  | "model" // 502: falló el modelo o su salida
  | "server" // otros 5xx
  | "network" // sin conexión o CORS
  | "timeout"
  | "unknown";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number;
  /** Segundos hasta poder reintentar, si el servidor lo indicó (Retry-After). */
  readonly retryAfter: number | null;

  constructor(kind: ApiErrorKind, status: number, retryAfter: number | null = null) {
    super(userMessage(kind));
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.retryAfter = retryAfter;
  }

  /** Errores que dejan al usuario sin poder operar durante un tiempo. */
  get isRestriction(): boolean {
    return this.kind === "blocked" || this.kind === "rate_limited";
  }
}

const MESSAGES: Record<ApiErrorKind, string> = {
  unauthenticated: "Tu sesión caducó. Inicia sesión de nuevo.",
  forbidden: "No tienes acceso a este recurso.",
  blocked:
    "Tu acceso está restringido temporalmente por enviar mensajes que no están permitidos.",
  guardrail:
    "Ese mensaje no se puede procesar. Responde la pregunta de la entrevista técnica con tus propias palabras.",
  validation: "Revisa los datos enviados e inténtalo de nuevo.",
  not_found: "No encontramos esa entrevista.",
  conflict: "La entrevista cambió de estado. La hemos recargado.",
  rate_limited: "Has alcanzado el límite de uso por hora.",
  model: "No se pudo generar la respuesta. Inténtalo de nuevo.",
  server: "El servidor tuvo un problema. Inténtalo de nuevo en un momento.",
  network: "No hay conexión con el servidor. Revisa tu red e inténtalo de nuevo.",
  timeout: "El servidor tardó demasiado en responder. Inténtalo de nuevo.",
  unknown: "Ocurrió un error inesperado. Inténtalo de nuevo.",
};

export function userMessage(kind: ApiErrorKind): string {
  return MESSAGES[kind];
}

export function parseRetryAfter(value: string | null): number | null {
  if (value === null) {
    return null;
  }
  const seconds = Number(value);
  return Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Convierte una respuesta HTTP de error en un ApiError. */
export function errorFromResponse(status: number, body: unknown, retryAfterHeader: string | null): ApiError {
  const retryAfter = parseRetryAfter(retryAfterHeader);
  const fromGateway = isRecord(body) && typeof body.message === "string" && !("detail" in body);

  switch (status) {
    case 400:
      return new ApiError("guardrail", status);
    case 403:
      if (fromGateway) {
        return new ApiError("unauthenticated", status);
      }
      return retryAfter !== null
        ? new ApiError("blocked", status, retryAfter)
        : new ApiError("forbidden", status);
    case 404:
      return new ApiError("not_found", status);
    case 409:
      return new ApiError("conflict", status);
    case 422:
      return new ApiError("validation", status);
    case 429:
      return new ApiError("rate_limited", status, retryAfter);
    case 502:
      return new ApiError("model", status);
    default:
      return new ApiError(status >= 500 ? "server" : "unknown", status);
  }
}
