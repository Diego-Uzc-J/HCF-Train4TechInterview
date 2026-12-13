// @vitest-environment node
/**
 * Contrato con el backend: los valores que usa la interfaz deben coincidir con los de la API.
 * Se leen directamente los archivos de Python, así un cambio en el backend rompe esta prueba.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { INTERVIEW_TYPES, LEVELS, MAX_ANSWER_CHARS, NUM_QUESTIONS_OPTIONS, ROLES, SESSION_STATUSES, TURN_TYPES } from "./api/types";

const BACKEND = resolve(__dirname, "../../backend/app");
const enums = readFileSync(resolve(BACKEND, "models/enums.py"), "utf-8");
const config = readFileSync(resolve(BACKEND, "config.py"), "utf-8");

/** Valores de una clase `class Nombre(StrEnum)` de enums.py. */
function enumValues(name: string): string[] {
  const block = enums.match(new RegExp(`class ${name}\\(StrEnum\\):([\\s\\S]*?)(?=\\nclass |\\n# |\\n[A-Z_]+:|$)`));
  if (!block) throw new Error(`No se encontró la clase ${name} en enums.py`);
  return [...block[1]!.matchAll(/=\s*"([^"]+)"/g)].map((m) => m[1]!);
}

describe("contrato con el backend", () => {
  it.each([
    ["Role", ROLES],
    ["Level", LEVELS],
    ["InterviewType", INTERVIEW_TYPES],
    ["SessionStatus", SESSION_STATUSES],
    ["TurnType", TURN_TYPES],
  ] as const)("%s coincide con enums.py", (name, values) => {
    expect([...values].sort()).toEqual(enumValues(name).sort());
  });

  it("las opciones de número de preguntas coinciden con ALLOWED_NUM_QUESTIONS", () => {
    const match = enums.match(/ALLOWED_NUM_QUESTIONS\s*=\s*\(([^)]*)\)/);
    expect(match).not.toBeNull();
    const backend = match![1]!.split(",").map((n) => Number(n.trim())).filter(Number.isFinite);
    expect([...NUM_QUESTIONS_OPTIONS]).toEqual(backend);
  });

  it("la longitud máxima de respuesta coincide con max_answer_chars", () => {
    const match = config.match(/max_answer_chars:\s*int\s*=\s*(\d+)/);
    expect(match).not.toBeNull();
    expect(MAX_ANSWER_CHARS).toBe(Number(match![1]));
  });

  it("el idioma de la API es español", () => {
    expect(enumValues("Language")).toEqual(["es"]);
  });
});
