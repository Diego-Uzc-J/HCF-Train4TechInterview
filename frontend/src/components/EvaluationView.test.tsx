import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { evaluation } from "../test/helpers";
import { EvaluationView, formatScore, scoreBand } from "./EvaluationView";

describe("scoreBand", () => {
  it.each([
    [10, "Excelente"],
    [9, "Excelente"],
    [8, "Sólido"],
    [7, "Sólido"],
    [6, "Aceptable"],
    [5, "Aceptable"],
    [4, "Por mejorar"],
    [1, "Por mejorar"],
  ])("%s -> %s", (score, label) => {
    expect(scoreBand(score).label).toBe(label);
  });
});

describe("formatScore", () => {
  it("usa la coma decimal y un decimal", () => {
    expect(formatScore(7.5)).toBe("7,5");
    expect(formatScore(8)).toBe("8,0");
  });
});

describe("EvaluationView", () => {
  it("muestra el puntaje global y el resumen", () => {
    render(<EvaluationView evaluation={evaluation({ puntaje_global: 7.3, resumen: "Buen trabajo, mejora los casos borde." })} />);
    expect(screen.getByLabelText("Puntaje global: 7,3 de 10")).toBeInTheDocument();
    expect(screen.getByText("Buen trabajo, mejora los casos borde.")).toBeInTheDocument();
    expect(screen.getByText("Sólido")).toBeInTheDocument();
  });

  it("muestra los cuatro criterios con su puntaje y su feedback", () => {
    render(<EvaluationView evaluation={evaluation()} />);
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(4);

    const [claridad, complejidad, casosBorde, comunicacion] = items as [HTMLElement, HTMLElement, HTMLElement, HTMLElement];
    expect(within(claridad).getByRole("heading", { name: "Claridad" })).toBeInTheDocument();
    expect(within(claridad).getByText(/8 \/ 10/)).toBeInTheDocument();
    expect(within(claridad).getByText("Explicaste con claridad la arquitectura.")).toBeInTheDocument();
    expect(within(complejidad).getByRole("heading", { name: "Complejidad" })).toBeInTheDocument();
    expect(within(casosBorde).getByRole("heading", { name: "Casos borde" })).toBeInTheDocument();
    expect(within(casosBorde).getByText("No mencionaste fallos parciales.")).toBeInTheDocument();
    expect(within(comunicacion).getByRole("heading", { name: "Comunicación" })).toBeInTheDocument();
  });

  it("cada barra tiene una descripción accesible y su ancho proporcional al puntaje", () => {
    render(<EvaluationView evaluation={evaluation()} />);
    const bar = screen.getByRole("img", { name: "Casos borde: 5 de 10" });
    expect((bar.firstElementChild as HTMLElement).style.width).toBe("50%");
  });

  it("el nivel de desempeño se indica con texto y no solo con color", () => {
    render(<EvaluationView evaluation={evaluation({ casos_borde: { score: 3, feedback: "Poco." } })} />);
    expect(screen.getByText(/3 \/ 10 · Por mejorar/)).toBeInTheDocument();
  });

  it("muestra el texto del modelo como texto plano, sin interpretarlo como HTML", () => {
    const { container } = render(
      <EvaluationView evaluation={evaluation({ resumen: "<img src=x onerror=alert(1)> y <b>negrita</b>" })} />,
    );
    expect(screen.getByText("<img src=x onerror=alert(1)> y <b>negrita</b>")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
  });
});
