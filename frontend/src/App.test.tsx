import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { App } from "./App";
import { ApiError } from "./api/errors";
import { AuthProvider } from "./auth/AuthContext";
import type { AuthService } from "./auth/cognito";
import type { AppConfig } from "./config";
import { RestrictionProvider } from "./restriction/RestrictionContext";
import { fakeApi, fakeAuth, summary } from "./test/helpers";

const CONFIG: AppConfig = {
  apiUrl: "https://x.test/Prod",
  region: "us-east-2",
  userPoolId: "us-east-2_AbCdEf",
  userPoolClientId: "client",
  identityPoolId: "us-east-2:pool",
};

function mount(auth: AuthService, api = fakeApi(), route = "/") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider service={auth}>
        <RestrictionProvider>
          <App config={CONFIG} api={api} />
        </RestrictionProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("App", () => {
  it("mientras recupera la sesión muestra un estado de carga", () => {
    mount(fakeAuth({ restore: () => new Promise(() => undefined) }));
    expect(screen.getByRole("status")).toHaveTextContent("Cargando");
  });

  it("sin sesión muestra el inicio de sesión y no llama a la API", async () => {
    const api = fakeApi();
    mount(fakeAuth(), api);
    expect(await screen.findByRole("heading", { name: "Inicia sesión" })).toBeInTheDocument();
    expect(api.listSessions).not.toHaveBeenCalled();
  });

  it("con sesión muestra la cabecera con el correo y la pantalla de inicio", async () => {
    const auth = fakeAuth({ restore: () => Promise.resolve({ email: "ana@example.com" }) });
    const api = fakeApi();
    api.listSessions.mockResolvedValue([summary()]);
    mount(auth, api);

    expect(await screen.findByRole("heading", { name: "Nueva entrevista" })).toBeInTheDocument();
    expect(screen.getByText("ana@example.com")).toBeInTheDocument();
    expect(await screen.findByText(/En curso · Pregunta 2 de 5/)).toBeInTheDocument();
  });

  it("al iniciar sesión entra a la aplicación", async () => {
    const auth = fakeAuth();
    const user = userEvent.setup();
    mount(auth);

    await user.type(await screen.findByLabelText("Correo electrónico"), "ana@example.com");
    await user.type(screen.getByLabelText("Contraseña"), "Correcta12345");
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByRole("heading", { name: "Nueva entrevista" })).toBeInTheDocument();
    expect(screen.getByText("ana@example.com")).toBeInTheDocument();
  });

  it("cerrar sesión borra la sesión y vuelve al inicio de sesión", async () => {
    const auth = fakeAuth({ restore: () => Promise.resolve({ email: "ana@example.com" }) });
    const user = userEvent.setup();
    mount(auth);

    await user.click(await screen.findByRole("button", { name: "Cerrar sesión" }));

    expect(auth.signOut).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("heading", { name: "Inicia sesión" })).toBeInTheDocument();
    expect(screen.queryByText("ana@example.com")).not.toBeInTheDocument();
  });

  it("un enlace directo a una entrevista exige iniciar sesión primero", async () => {
    const api = fakeApi();
    mount(fakeAuth(), api, `/interview/${"a".repeat(32)}`);
    expect(await screen.findByRole("heading", { name: "Inicia sesión" })).toBeInTheDocument();
    expect(api.getSession).not.toHaveBeenCalled();
  });

  it("una ruta desconocida lleva al inicio", async () => {
    const auth = fakeAuth({ restore: () => Promise.resolve({ email: "ana@example.com" }) });
    mount(auth, fakeApi(), "/no-existe");
    expect(await screen.findByRole("heading", { name: "Nueva entrevista" })).toBeInTheDocument();
  });

  it("un bloqueo temporal aparece como aviso en toda la aplicación", async () => {
    const auth = fakeAuth({ restore: () => Promise.resolve({ email: "ana@example.com" }) });
    const api = fakeApi();
    api.listSessions.mockRejectedValue(new ApiError("blocked", 403, 600));
    // El cliente real avisa de la restricción; aquí se comprueba solo el error mostrado en la página.
    mount(auth, api);
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
  });
});
