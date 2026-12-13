/** Errores de Cognito traducidos a mensajes para la persona usuaria. */

export type AuthErrorCode =
  | "invalid_credentials"
  | "not_confirmed"
  | "user_exists"
  | "invalid_code"
  | "expired_code"
  | "weak_password"
  | "invalid_email"
  | "too_many_requests"
  | "network"
  | "unsupported"
  | "unknown";

export class AuthError extends Error {
  readonly code: AuthErrorCode;

  constructor(code: AuthErrorCode) {
    super(AUTH_MESSAGES[code]);
    this.name = "AuthError";
    this.code = code;
  }
}

export const AUTH_MESSAGES: Record<AuthErrorCode, string> = {
  invalid_credentials: "El correo o la contraseña no son correctos.",
  not_confirmed: "Tu cuenta aún no está verificada. Escribe el código que enviamos a tu correo.",
  user_exists: "Ya existe una cuenta con ese correo. Inicia sesión.",
  invalid_code: "El código no es correcto. Revísalo e inténtalo de nuevo.",
  expired_code: "El código caducó. Solicita uno nuevo.",
  weak_password: "La contraseña no cumple los requisitos.",
  invalid_email: "El correo no es válido.",
  too_many_requests: "Demasiados intentos. Espera unos minutos e inténtalo de nuevo.",
  network: "No hay conexión con el servicio de cuentas. Revisa tu red e inténtalo de nuevo.",
  unsupported: "Esta cuenta necesita un paso adicional que la aplicación no admite todavía.",
  unknown: "No se pudo completar la operación. Inténtalo de nuevo.",
};

const BY_CODE: Record<string, AuthErrorCode> = {
  NotAuthorizedException: "invalid_credentials",
  UserNotFoundException: "invalid_credentials",
  UserNotConfirmedException: "not_confirmed",
  UsernameExistsException: "user_exists",
  CodeMismatchException: "invalid_code",
  ExpiredCodeException: "expired_code",
  InvalidPasswordException: "weak_password",
  InvalidParameterException: "weak_password",
  LimitExceededException: "too_many_requests",
  TooManyRequestsException: "too_many_requests",
  TooManyFailedAttemptsException: "too_many_requests",
  NetworkError: "network",
  RequestTimeoutError: "network",
  PasswordResetRequiredException: "unsupported",
};

/** Traduce el error de amazon-cognito-identity-js (que expone `code` o `name`). */
export function toAuthError(error: unknown): AuthError {
  if (error instanceof AuthError) {
    return error;
  }
  const candidate = error as { code?: unknown; name?: unknown } | null;
  const key = typeof candidate?.code === "string" ? candidate.code : candidate?.name;
  const code = typeof key === "string" ? BY_CODE[key] : undefined;
  return new AuthError(code ?? "unknown");
}

const PASSWORD_RULES: { test: (value: string) => boolean; message: string }[] = [
  { test: (v) => v.length >= 10, message: "al menos 10 caracteres" },
  { test: (v) => /[a-z]/.test(v), message: "una minúscula" },
  { test: (v) => /[A-Z]/.test(v), message: "una mayúscula" },
  { test: (v) => /\d/.test(v), message: "un número" },
];

/** Requisitos de contraseña que faltan (los mismos que exige el User Pool). */
export function missingPasswordRules(password: string): string[] {
  return PASSWORD_RULES.filter((rule) => !rule.test(password)).map((rule) => rule.message);
}

export const PASSWORD_HINT = "Mínimo 10 caracteres, con mayúscula, minúscula y número.";

export function isValidEmail(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}
