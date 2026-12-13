import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { summary } from "../test/helpers";
import { SessionList, progressText } from "./SessionList";

const renderList = (sessions: ReturnType<typeof summary>[]) =>
  render(
    <MemoryRouter>
      <SessionList sessions={sessions} />
    </MemoryRouter>,
  );

describe("progressText", () => {
  it("indica la pregunta actual de las totales si está en curso", () => {
    expect(progressText(summary({ current_question: 3, num_questions: 5 }))).toBe("En curso · Pregunta 3 de 5");
  });

  it("indica el total si está completada, con singular y plural", () => {
    expect(progressText(summary({ status: "COMPLETED", num_questions: 5 }))).toBe("Completada · 5 preguntas");
    expect(progressText(summary({ status: "COMPLETED", num_questions: 1 }))).toBe("Completada · 1 pregunta");
  });
});

describe("SessionList", () => {
  it("sin entrevistas muestra un mensaje para empezar", () => {
    renderList([]);
    expect(screen.getByText(/Todavía no tienes entrevistas/)).toBeInTheDocument();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });

  it("muestra rol, nivel, tipo y progreso de cada entrevista", () => {
    renderList([summary({ session_id: "1".repeat(32), current_question: 2, num_questions: 5 })]);
    const item = screen.getByRole("listitem");
    expect(within(item).getByText("Backend · Senior · Diseño de sistemas")).toBeInTheDocument();
    expect(within(item).getByText("En curso · Pregunta 2 de 5")).toBeInTheDocument();
  });

  it("una entrevista en curso permite continuar y enlaza a su página", () => {
    renderList([summary({ session_id: "2".repeat(32) })]);
    const link = screen.getByRole("link", { name: /Continuar: Backend/ });
    expect(link).toHaveAttribute("href", `/interview/${"2".repeat(32)}`);
    expect(link).toHaveTextContent("Continuar");
  });

  it("una entrevista completada permite ver los resultados", () => {
    renderList([summary({ session_id: "3".repeat(32), status: "COMPLETED" })]);
    const link = screen.getByRole("link", { name: /Ver resultados: Backend/ });
    expect(link).toHaveAttribute("href", `/interview/${"3".repeat(32)}`);
  });

  it("muestra varias entrevistas en el orden recibido", () => {
    renderList([
      summary({ session_id: "a".repeat(32), role: "Cloud" }),
      summary({ session_id: "b".repeat(32), role: "Data" }),
    ]);
    const titles = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(titles[0]).toContain("Cloud");
    expect(titles[1]).toContain("Datos");
  });

  it("incluye la fecha de creación en un elemento time", () => {
    const { container } = renderList([summary({ created_at: "2026-12-12T18:30:00Z" })]);
    expect(container.querySelector("time")).toHaveAttribute("datetime", "2026-12-12T18:30:00Z");
  });
});
