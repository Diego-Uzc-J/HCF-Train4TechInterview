import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import { Route, Routes, useParams } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { ApiError } from "../api/errors";
import { RestrictionBanner } from "../components/RestrictionBanner";
import { useRestriction } from "../restriction/RestrictionContext";
import { fakeApi, renderApp, summary } from "../test/helpers";
import { HomePage } from "./HomePage";

function Destination() {
  const { id } = useParams();
  return <p>Entrevista {id}</p>;
}

const routes = (extra?: React.ReactNode) => (
  <Routes>
    <Route path="/" element={<><HomePage />{extra}</>} />
    <Route path="/interview/:id" element={<Destination />} />
  </Routes>
);

describe("HomePage", () => {
  it("muestra el formulario y el historial con el progreso de cada entrevista", async () => {
    const api = fakeApi();
    api.listSessions.mockResolvedValue([
      summary({ session_id: "1".repeat(32), current_question: 3, num_questions: 5 }),
      summary({ session_id: "2".repeat(32), status: "COMPLETED", num_questions: 1, role: "Cloud" }),
    ]);
    renderApp(<HomePage />, { api, routes: routes() });

    expect(screen.getByRole("heading", { name: "Nueva entrevista" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Cargando tus entrevistas");
    expect(await screen.findByText("En curso · Pregunta 3 de 5")).toBeInTheDocument();
    expect(screen.getByText("Completada · 1 pregunta")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Continuar|Ver resultados/ })).toHaveLength(2);
  });

  it("sin historial invita a empezar", async () => {
    renderApp(<HomePage />, { routes: routes() });
    expect(await screen.findByText(/Todavía no tienes entrevistas/)).toBeInTheDocument();
  });

  it("un fallo al cargar el historial permite reintentar", async () => {
    const api = fakeApi();
    api.listSessions.mockRejectedValueOnce(new ApiError("network", 0)).mockResolvedValueOnce([summary()]);
    const user = userEvent.setup();
    renderApp(<HomePage />, { api, routes: routes() });

    expect(await screen.findByRole("alert")).toHaveTextContent("No hay conexión");
    await user.click(screen.getByRole("button", { name: "Reintentar" }));

    expect(await screen.findByText(/En curso · Pregunta 2 de 5/)).toBeInTheDocument();
    expect(api.listSessions).toHaveBeenCalledTimes(2);
  });

  it("crea la entrevista con lo elegido y navega a ella", async () => {
    const api = fakeApi();
    api.createSession.mockResolvedValue({
      session_id: "f".repeat(32),
      question: "¿Q?",
      question_number: 1,
      total_questions: 5,
    });
    const user = userEvent.setup();
    renderApp(<HomePage />, { api, routes: routes() });
    await screen.findByText(/Todavía no tienes/);

    await user.selectOptions(screen.getByLabelText("Rol"), "Cloud");
    await user.click(screen.getByRole("radio", { name: /Completa/ }));
    await user.click(screen.getByRole("button", { name: "Comenzar entrevista" }));

    expect(await screen.findByText(`Entrevista ${"f".repeat(32)}`)).toBeInTheDocument();
    expect(api.createSession).toHaveBeenCalledWith({
      role: "Cloud",
      level: "Junior",
      interview_type: "conceptos",
      language: "es",
      num_questions: 5,
    });
  });

  it("mientras crea la entrevista indica que prepara la primera pregunta", async () => {
    const api = fakeApi();
    api.createSession.mockReturnValue(new Promise(() => undefined));
    const user = userEvent.setup();
    renderApp(<HomePage />, { api, routes: routes() });
    await screen.findByText(/Todavía no tienes/);

    await user.click(screen.getByRole("button", { name: "Comenzar entrevista" }));

    expect(screen.getByRole("button", { name: /Preparando la primera pregunta/ })).toBeDisabled();
  });

  it("si no se puede crear, muestra el motivo y vuelve a habilitar el formulario", async () => {
    const api = fakeApi();
    api.createSession.mockRejectedValue(new ApiError("rate_limited", 429, 1200));
    const user = userEvent.setup();
    renderApp(<HomePage />, { api, routes: routes() });
    await screen.findByText(/Todavía no tienes/);

    await user.click(screen.getByRole("button", { name: "Comenzar entrevista" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Has alcanzado el límite de uso por hora");
    expect(screen.getByRole("button", { name: "Comenzar entrevista" })).toBeEnabled();
  });

  it("si la creación falla por un límite, no duplica el aviso global", async () => {
    let report!: ReturnType<typeof useRestriction>["report"];
    function Grab() {
      report = useRestriction().report;
      return null;
    }
    const api = fakeApi();
    const error = new ApiError("rate_limited", 429, 900);
    api.createSession.mockImplementation(async () => {
      report(error);
      throw error;
    });
    const user = userEvent.setup();
    renderApp(<HomePage />, {
      api,
      routes: routes(
        <>
          <Grab />
          <RestrictionBanner />
        </>,
      ),
    });
    await screen.findByText(/Todavía no tienes/);

    await user.click(screen.getByRole("button", { name: "Comenzar entrevista" }));

    expect(await screen.findByTestId("restriction-countdown")).toHaveTextContent("15 min 00 s");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("con una restricción activa no se puede empezar otra entrevista", async () => {
    function Reporter() {
      const { report } = useRestriction();
      useEffect(() => report(new ApiError("blocked", 403, 600)), [report]);
      return null;
    }
    renderApp(<HomePage />, { routes: routes(<Reporter />) });
    await screen.findByText(/Todavía no tienes/);

    await waitFor(() => expect(screen.getByRole("button", { name: "Comenzar entrevista" })).toBeDisabled());
    expect(screen.getByText(/hasta que termine la restricción/)).toBeInTheDocument();
  });

  it("el historial no se muestra hasta que carga (sin parpadeo de lista vacía)", async () => {
    const api = fakeApi();
    api.listSessions.mockReturnValue(new Promise(() => undefined));
    renderApp(<HomePage />, { api, routes: routes() });
    expect(screen.queryByText(/Todavía no tienes/)).not.toBeInTheDocument();
    const history = screen.getByRole("heading", { name: "Tus entrevistas" }).closest("section")!;
    expect(within(history).getByRole("status")).toBeInTheDocument();
    await act(async () => undefined);
  });
});
