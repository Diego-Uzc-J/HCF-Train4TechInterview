import {
  CodeMismatchException,
  ExpiredCodeException,
  InvalidPasswordException,
  NotAuthorizedException,
  TooManyRequestsException,
  UserNotFoundException,
  UsernameExistsException,
} from "amazon-cognito-identity-js";
import { describe, expect, it } from "vitest";

import {
  AUTH_MESSAGES,
  AuthError,
  isValidEmail,
  missingPasswordRules,
  toAuthError,
  type AuthErrorCode,
} from "./errors";

describe("toAuthError", () => {
  it.each<[string, unknown, AuthErrorCode]>([
    ["contraseña incorrecta", new NotAuthorizedException("Incorrect username or password."), "invalid_credentials"],
    ["usuario inexistente se muestra igual que contraseña incorrecta", new UserNotFoundException(), "invalid_credentials"],
    ["cuenta ya existente", new UsernameExistsException(), "user_exists"],
    ["código incorrecto", new CodeMismatchException(), "invalid_code"],
    ["código caducado", new ExpiredCodeException(), "expired_code"],
    ["contraseña débil", new InvalidPasswordException(), "weak_password"],
    ["demasiadas peticiones", new TooManyRequestsException(), "too_many_requests"],
    ["error con name de Cognito", { name: "LimitExceededException" }, "too_many_requests"],
    ["error con code (formato antiguo)", { code: "UserNotConfirmedException" }, "not_confirmed"],
    ["sin red", { name: "NetworkError" }, "network"],
    ["tiempo agotado", { name: "RequestTimeoutError" }, "network"],
    ["error desconocido", new Error("algo raro"), "unknown"],
    ["valor que no es un error", "texto", "unknown"],
    ["null", null, "unknown"],
  ])("%s", (_name, input, code) => {
    expect(toAuthError(input).code).toBe(code);
  });

  it("deja pasar un AuthError ya traducido", () => {
    const original = new AuthError("not_confirmed");
    expect(toAuthError(original)).toBe(original);
  });

  it("el mensaje es el nuestro, en español, y no repite el texto de Cognito", () => {
    const error = toAuthError(new NotAuthorizedException("Incorrect username or password."));
    expect(error.message).toBe(AUTH_MESSAGES.invalid_credentials);
    expect(error.message).not.toContain("Incorrect");
  });

  it("no revela si el correo existe", () => {
    expect(toAuthError(new UserNotFoundException()).message).toBe(
      toAuthError(new NotAuthorizedException()).message,
    );
  });
});

describe("contraseñas", () => {
  it("acepta una contraseña que cumple la política del User Pool", () => {
    expect(missingPasswordRules("Correcta1234")).toEqual([]);
  });

  it.each([
    ["corta", "Ab1", ["al menos 10 caracteres"]],
    ["sin mayúscula", "minuscula123", ["una mayúscula"]],
    ["sin minúscula", "MAYUSCULA123", ["una minúscula"]],
    ["sin número", "SinNumeroAqui", ["un número"]],
    ["vacía", "", ["al menos 10 caracteres", "una minúscula", "una mayúscula", "un número"]],
  ])("%s", (_name, password, missing) => {
    expect(missingPasswordRules(password)).toEqual(missing);
  });
});

describe("isValidEmail", () => {
  it.each([
    ["ana@example.com", true],
    ["  ana@example.com  ", true],
    ["a.b+c@sub.dominio.org", true],
    ["ana@", false],
    ["@example.com", false],
    ["ana example.com", false],
    ["ana@example", false],
    ["", false],
  ])("%j -> %s", (value, expected) => {
    expect(isValidEmail(value)).toBe(expected);
  });
});
