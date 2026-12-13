import { NotAuthorizedException, UserAlreadyAuthenticatedException, type CognitoAuth } from "amazon-cognito-identity-js";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AppConfig } from "../config";
import { CognitoAuthService } from "./cognito";

const CONFIG: AppConfig = {
  apiUrl: "https://x.test/Prod",
  region: "us-east-2",
  userPoolId: "us-east-2_AbCdEf",
  userPoolClientId: "client123",
  identityPoolId: "us-east-2:pool",
};

const idToken = (email = "ana@example.com") => ({ payload: { email }, toString: () => "jwt-id-token" });

function setup() {
  const auth = {
    fetchAuthSession: vi.fn().mockResolvedValue({ tokens: { idToken: idToken() } }),
    signIn: vi.fn().mockResolvedValue({ isSignedIn: true, nextStep: { signInStep: "DONE" } }),
    signUp: vi.fn().mockResolvedValue({}),
    confirmSignUp: vi.fn().mockResolvedValue({}),
    resendSignUpCode: vi.fn().mockResolvedValue({}),
    signOut: vi.fn().mockResolvedValue(undefined),
  };
  const service = new CognitoAuthService(CONFIG, auth as unknown as CognitoAuth);
  return { service, auth };
}

describe("restore", () => {
  it("devuelve el usuario de la sesión guardada", async () => {
    const { service } = setup();
    await expect(service.restore()).resolves.toEqual({ email: "ana@example.com" });
  });

  it("devuelve null si no hay tokens", async () => {
    const { service, auth } = setup();
    auth.fetchAuthSession.mockResolvedValue({ tokens: undefined });
    await expect(service.restore()).resolves.toBeNull();
  });

  it("devuelve null (y no falla) si recuperar la sesión lanza un error", async () => {
    const { service, auth } = setup();
    auth.fetchAuthSession.mockRejectedValue(new Error("red"));
    await expect(service.restore()).resolves.toBeNull();
  });
});

describe("signIn", () => {
  it("normaliza el correo y devuelve el usuario", async () => {
    const { service, auth } = setup();
    await expect(service.signIn("  Ana@Example.COM ", "Clave12345")).resolves.toEqual({ email: "ana@example.com" });
    expect(auth.signIn).toHaveBeenCalledWith({ username: "ana@example.com", password: "Clave12345" });
  });

  it("traduce una contraseña incorrecta", async () => {
    const { service, auth } = setup();
    auth.signIn.mockRejectedValue(new NotAuthorizedException("Incorrect username or password."));
    await expect(service.signIn("a@b.co", "mala")).rejects.toMatchObject({ code: "invalid_credentials" });
  });

  it("una cuenta sin verificar pide el código", async () => {
    const { service, auth } = setup();
    auth.signIn.mockResolvedValue({ isSignedIn: false, nextStep: { signInStep: "CONFIRM_SIGN_UP" } });
    await expect(service.signIn("a@b.co", "x")).rejects.toMatchObject({ code: "not_confirmed" });
  });

  it.each(["CONFIRM_SIGN_IN_WITH_TOTP_CODE", "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED", "RESET_PASSWORD"])(
    "el paso adicional %s no está soportado",
    async (step) => {
      const { service, auth } = setup();
      auth.signIn.mockResolvedValue({ isSignedIn: false, nextStep: { signInStep: step } });
      await expect(service.signIn("a@b.co", "x")).rejects.toMatchObject({ code: "unsupported" });
    },
  );

  it("si quedaba una sesión guardada, la cierra y vuelve a intentar una sola vez", async () => {
    const { service, auth } = setup();
    auth.signIn
      .mockRejectedValueOnce(new UserAlreadyAuthenticatedException())
      .mockResolvedValueOnce({ isSignedIn: true, nextStep: { signInStep: "DONE" } });

    await expect(service.signIn("a@b.co", "x")).resolves.toEqual({ email: "ana@example.com" });
    expect(auth.signOut).toHaveBeenCalledTimes(1);
    expect(auth.signIn).toHaveBeenCalledTimes(2);
  });

  it("no entra en bucle si sigue habiendo una sesión", async () => {
    const { service, auth } = setup();
    auth.signIn.mockRejectedValue(new UserAlreadyAuthenticatedException());
    await expect(service.signIn("a@b.co", "x")).rejects.toBeDefined();
    expect(auth.signIn).toHaveBeenCalledTimes(2);
  });

  it("falla si, tras entrar, no hay ID token", async () => {
    const { service, auth } = setup();
    auth.fetchAuthSession.mockResolvedValue({ tokens: undefined });
    await expect(service.signIn("a@b.co", "x")).rejects.toMatchObject({ code: "unknown" });
  });
});

describe("registro", () => {
  it("signUp envía el correo como usuario y como atributo", async () => {
    const { service, auth } = setup();
    await service.signUp(" Ana@Example.com ", "Clave12345");
    expect(auth.signUp).toHaveBeenCalledWith({
      username: "ana@example.com",
      password: "Clave12345",
      options: { userAttributes: { email: "ana@example.com" } },
    });
  });

  it("traduce los errores de registro", async () => {
    const { service, auth } = setup();
    auth.signUp.mockRejectedValue({ name: "UsernameExistsException" });
    await expect(service.signUp("a@b.co", "x")).rejects.toMatchObject({ code: "user_exists" });
  });

  it("confirmSignUp recorta el código", async () => {
    const { service, auth } = setup();
    await service.confirmSignUp("A@B.co", " 123456 ");
    expect(auth.confirmSignUp).toHaveBeenCalledWith({ username: "a@b.co", confirmationCode: "123456" });
  });

  it("confirmSignUp traduce un código incorrecto", async () => {
    const { service, auth } = setup();
    auth.confirmSignUp.mockRejectedValue({ name: "CodeMismatchException" });
    await expect(service.confirmSignUp("a@b.co", "0")).rejects.toMatchObject({ code: "invalid_code" });
  });

  it("resendCode reenvía al correo normalizado", async () => {
    const { service, auth } = setup();
    await service.resendCode("A@B.co");
    expect(auth.resendSignUpCode).toHaveBeenCalledWith({ username: "a@b.co" });
  });
});

describe("signOut", () => {
  it("cierra la sesión sin esperar a Cognito", () => {
    const { service, auth } = setup();
    expect(service.signOut()).toBeUndefined();
    expect(auth.signOut).toHaveBeenCalledTimes(1);
  });

  it("no lanza si la revocación falla", async () => {
    const { service, auth } = setup();
    auth.signOut.mockRejectedValue(new Error("sin red"));
    expect(() => service.signOut()).not.toThrow();
    await Promise.resolve();
  });
});

describe("credenciales", () => {
  beforeEach(() => vi.clearAllMocks());

  it("pide el ID token de la sesión para obtenerlas (falla si no hay sesión)", async () => {
    const { service, auth } = setup();
    auth.fetchAuthSession.mockResolvedValue({ tokens: undefined });
    await expect(service.get()).rejects.toMatchObject({ code: "invalid_credentials" });
  });
});
