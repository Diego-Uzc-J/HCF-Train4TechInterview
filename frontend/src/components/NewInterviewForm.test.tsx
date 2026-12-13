import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { NewInterviewForm } from "./NewInterviewForm";

describe("NewInterviewForm", () => {
  it("ofrece los roles, niveles y tipos de entrevista, con las etiquetas en español", () => {
    render(<NewInterviewForm onSubmit={vi.fn()} submitting={false} />);

    const roles = screen.getAllByRole("option").map((o) => o.textContent);
    expect(roles).toEqual(
      expect.arrayContaining(["Backend", "Frontend", "DevOps", "Datos", "Cloud", "Junior", "Semi-Senior", "Senior"]),
    );
    expect(screen.getByRole("option", { name: "Diseño de sistemas" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Diagnóstico de fallos" })).toBeInTheDocument();
  });

  it("por defecto elige la entrevista rápida de 1 pregunta", () => {
    render(<NewInterviewForm onSubmit={vi.fn()} submitting={false} />);
    expect(screen.getByRole("radio", { name: /Rápida \(1 pregunta\)/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /Completa \(5 preguntas\)/ })).not.toBeChecked();
  });

  it("envía rol, nivel, tipo, idioma y número de preguntas elegidos", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<NewInterviewForm onSubmit={onSubmit} submitting={false} />);

    await user.selectOptions(screen.getByLabelText("Rol"), "DevOps");
    await user.selectOptions(screen.getByLabelText("Nivel"), "Senior");
    await user.selectOptions(screen.getByLabelText("Tipo de entrevista"), "troubleshooting");
    await user.click(screen.getByRole("radio", { name: /Completa/ }));
    await user.click(screen.getByRole("button", { name: "Comenzar entrevista" }));

    expect(onSubmit).toHaveBeenCalledWith({
      role: "DevOps",
      level: "Senior",
      interview_type: "troubleshooting",
      language: "es",
      num_questions: 5,
    });
  });

  it("muestra una descripción del tipo elegido", async () => {
    const user = userEvent.setup();
    render(<NewInterviewForm onSubmit={vi.fn()} submitting={false} />);
    await user.selectOptions(screen.getByLabelText("Tipo de entrevista"), "diseno_sistemas");
    expect(screen.getByText("Arquitectura, escalabilidad y trade-offs.")).toBeInTheDocument();
  });

  it("mientras se crea la entrevista el botón se deshabilita y no se puede enviar dos veces", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<NewInterviewForm onSubmit={onSubmit} submitting />);

    const button = screen.getByRole("button", { name: /Preparando la primera pregunta/ });
    expect(button).toBeDisabled();
    await user.click(button);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("si hay una restricción, explica el motivo y no permite empezar", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<NewInterviewForm onSubmit={onSubmit} submitting={false} disabledReason="Espera a que termine el bloqueo." />);

    expect(screen.getByText("Espera a que termine el bloqueo.")).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Comenzar entrevista" });
    expect(button).toBeDisabled();
    await user.click(button);
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
