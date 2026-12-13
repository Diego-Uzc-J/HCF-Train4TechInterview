import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { AuthError } from "../auth/errors";
import { fakeAuth, renderApp } from "../test/helpers";
import { LoginPage } from "./LoginPage";

const GOOD = "Correcta12345";

async function fill(user: ReturnType<typeof userEvent.setup>, email: string, password?: string) {
  await user.type(screen.getByLabelText("Correo electrónico"), email);
  if (password !== undefined) {
    await user.type(screen.getByLabelText("Contraseña"), password);
  }
}

describe("inicio de sesión", () => {
  it("muestra el formulario de acceso", () => {
    renderApp(<LoginPage />);
    expect(screen.getByRole("heading", { name: "Inicia sesión" })).toBeInTheDocument();
    expect(screen.getByLabelText("Correo electrónico")).toBeInTheDocument();
    expect(screen.getByLabelText("Contraseña")).toHaveAttribute("type", "password");
    expect(screen.getByRole("button", { name: "Entrar" })).toBeEnabled();
  });

  it("entra con el correo y la contraseña", async () => {
    const auth = fakeAuth();
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });

    await fill(user, "ana@example.com", GOOD);
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(auth.signIn).toHaveBeenCalledWith("ana@example.com", GOOD);
  });

  it("no llama a Cognito si el correo no es válido", async () => {
    const auth = fakeAuth();
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });

    await fill(user, "no-es-un-correo", GOOD);
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("El correo no es válido");
    expect(auth.signIn).not.toHaveBeenCalled();
  });

  it("muestra un mensaje claro si las credenciales son incorrectas", async () => {
    const auth = fakeAuth({ signIn: () => Promise.reject(new AuthError("invalid_credentials")) });
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });

    await fill(user, "ana@example.com", "mala");
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("El correo o la contraseña no son correctos");
    expect(screen.getByRole("button", { name: "Entrar" })).toBeEnabled();
  });

  it("si la cuenta no está verificada, pasa al paso del código", async () => {
    const auth = fakeAuth({ signIn: () => Promise.reject(new AuthError("not_confirmed")) });
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });

    await fill(user, "ana@example.com", GOOD);
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByRole("heading", { name: "Verifica tu correo" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("aún no está verificada");
    expect(screen.getByLabelText("Código de verificación")).toBeInTheDocument();
  });

  it("deshabilita el botón mientras entra", async () => {
    let finish!: () => void;
    const auth = fakeAuth({ signIn: () => new Promise((resolve) => (finish = () => resolve({ email: "a@b.co" }))) });
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });

    await fill(user, "ana@example.com", GOOD);
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(screen.getByRole("button", { name: "Un momento…" })).toBeDisabled();
    finish();
  });
});

describe("registro", () => {
  async function toRegister(user: ReturnType<typeof userEvent.setup>) {
    await user.click(screen.getByRole("button", { name: "Crear una cuenta" }));
  }

  it("cambia al formulario de registro y muestra los requisitos de la contraseña", async () => {
    const user = userEvent.setup();
    renderApp(<LoginPage />);
    await toRegister(user);

    expect(screen.getByRole("heading", { name: "Crea tu cuenta" })).toBeInTheDocument();
    expect(screen.getByText(/Mínimo 10 caracteres, con mayúscula, minúscula y número/)).toBeInTheDocument();
    expect(screen.getByLabelText("Contraseña")).toHaveAttribute("autocomplete", "new-password");
  });

  it("indica qué le falta a una contraseña débil sin llamar a Cognito", async () => {
    const auth = fakeAuth();
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });
    await toRegister(user);

    await fill(user, "ana@example.com", "corta");
    await user.click(screen.getByRole("button", { name: "Crear cuenta" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("al menos 10 caracteres");
    expect(alert).toHaveTextContent("una mayúscula");
    expect(alert).toHaveTextContent("un número");
    expect(auth.signUp).not.toHaveBeenCalled();
  });

  it("registra, pide el código y entra directamente al verificarlo", async () => {
    const auth = fakeAuth();
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });
    await toRegister(user);

    await fill(user, "ana@example.com", GOOD);
    await user.click(screen.getByRole("button", { name: "Crear cuenta" }));

    expect(auth.signUp).toHaveBeenCalledWith("ana@example.com", GOOD);
    expect(await screen.findByRole("heading", { name: "Verifica tu correo" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("ana@example.com");

    await user.type(screen.getByLabelText("Código de verificación"), "123456");
    await user.click(screen.getByRole("button", { name: "Verificar" }));

    expect(auth.confirmSignUp).toHaveBeenCalledWith("ana@example.com", "123456");
    expect(auth.signIn).toHaveBeenCalledWith("ana@example.com", GOOD);
  });

  it("un código incorrecto muestra el error y deja reintentar", async () => {
    const auth = fakeAuth({ confirmSignUp: () => Promise.reject(new AuthError("invalid_code")) });
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });
    await toRegister(user);
    await fill(user, "ana@example.com", GOOD);
    await user.click(screen.getByRole("button", { name: "Crear cuenta" }));

    await user.type(await screen.findByLabelText("Código de verificación"), "000000");
    await user.click(screen.getByRole("button", { name: "Verificar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("El código no es correcto");
    expect(auth.signIn).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Verificar" })).toBeEnabled();
  });

  it("permite reenviar el código", async () => {
    const auth = fakeAuth();
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });
    await toRegister(user);
    await fill(user, "ana@example.com", GOOD);
    await user.click(screen.getByRole("button", { name: "Crear cuenta" }));

    await user.click(await screen.findByRole("button", { name: "Reenviar código" }));

    expect(auth.resendCode).toHaveBeenCalledWith("ana@example.com");
    expect(await screen.findByText(/Enviamos un nuevo código/)).toBeInTheDocument();
  });

  it("informa si ya existe una cuenta con ese correo", async () => {
    const auth = fakeAuth({ signUp: () => Promise.reject(new AuthError("user_exists")) });
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });
    await toRegister(user);
    await fill(user, "ana@example.com", GOOD);
    await user.click(screen.getByRole("button", { name: "Crear cuenta" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Ya existe una cuenta");
  });

  it("se puede volver a iniciar sesión desde el registro y el código", async () => {
    const user = userEvent.setup();
    renderApp(<LoginPage />);
    await toRegister(user);
    await user.click(screen.getByRole("button", { name: "Ya tengo cuenta" }));
    expect(screen.getByRole("heading", { name: "Inicia sesión" })).toBeInTheDocument();
  });

  it("tras verificar, si la entrada automática falla muestra el error y deja volver a iniciar sesión", async () => {
    const auth = fakeAuth({ signIn: () => Promise.reject(new AuthError("network")) });
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });
    await toRegister(user);
    await fill(user, "ana@example.com", GOOD);
    await user.click(screen.getByRole("button", { name: "Crear cuenta" }));
    await user.type(await screen.findByLabelText("Código de verificación"), "123456");
    await user.click(screen.getByRole("button", { name: "Verificar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("No hay conexión");
    expect(auth.confirmSignUp).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: "Volver a iniciar sesión" }));
    expect(screen.getByRole("heading", { name: "Inicia sesión" })).toBeInTheDocument();
  });
});

describe("validación de campos", () => {
  it("no envía el inicio de sesión sin contraseña", async () => {
    const auth = fakeAuth();
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });

    await fill(user, "ana@example.com");
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Escribe tu contraseña");
    expect(auth.signIn).not.toHaveBeenCalled();
  });

  it("no envía el registro sin contraseña", async () => {
    const auth = fakeAuth();
    const user = userEvent.setup();
    renderApp(<LoginPage />, { auth });
    await user.click(screen.getByRole("button", { name: "Crear una cuenta" }));

    await fill(user, "ana@example.com");
    await user.click(screen.getByRole("button", { name: "Crear cuenta" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Escribe tu contraseña");
    expect(auth.signUp).not.toHaveBeenCalled();
  });
});
