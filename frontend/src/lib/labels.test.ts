import { describe, expect, it } from "vitest";

import { CRITERIA, INTERVIEW_TYPES, LEVELS, ROLES, SESSION_STATUSES } from "../api/types";
import {
  CRITERION_HINTS,
  CRITERION_LABELS,
  LEVEL_LABELS,
  ROLE_LABELS,
  STATUS_LABELS,
  TYPE_HINTS,
  TYPE_LABELS,
  formatDate,
  formatDuration,
} from "./labels";

describe("etiquetas", () => {
  it("cada valor del contrato tiene su etiqueta en español", () => {
    for (const value of ROLES) expect(ROLE_LABELS[value]).toBeTruthy();
    for (const value of LEVELS) expect(LEVEL_LABELS[value]).toBeTruthy();
    for (const value of INTERVIEW_TYPES) {
      expect(TYPE_LABELS[value]).toBeTruthy();
      expect(TYPE_HINTS[value]).toBeTruthy();
    }
    for (const value of CRITERIA) {
      expect(CRITERION_LABELS[value]).toBeTruthy();
      expect(CRITERION_HINTS[value]).toBeTruthy();
    }
    for (const value of SESSION_STATUSES) expect(STATUS_LABELS[value]).toBeTruthy();
  });

  it("los tipos de entrevista no muestran el identificador interno", () => {
    expect(TYPE_LABELS.diseno_sistemas).toBe("Diseño de sistemas");
    expect(Object.values(TYPE_LABELS).some((label) => label.includes("_"))).toBe(false);
  });
});

describe("formatDuration", () => {
  it.each([
    [0, "0 s"],
    [1, "1 s"],
    [45, "45 s"],
    [59.2, "1 min 00 s"],
    [60, "1 min 00 s"],
    [125, "2 min 05 s"],
    [3598, "59 min 58 s"],
    [3600, "1 h 00 min"],
    [3725, "1 h 02 min"],
    [-5, "0 s"],
  ])("%s segundos -> %s", (seconds, expected) => {
    expect(formatDuration(seconds)).toBe(expected);
  });
});

describe("formatDate", () => {
  it("formatea una fecha ISO en español", () => {
    const text = formatDate("2026-12-12T18:30:00Z");
    expect(text).toContain("2026");
    expect(text).toMatch(/dic/i);
  });

  it("devuelve cadena vacía si la fecha no es válida", () => {
    expect(formatDate("no es una fecha")).toBe("");
  });
});
