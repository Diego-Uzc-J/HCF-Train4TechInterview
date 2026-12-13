import { useState, type FormEvent } from "react";

import {
  INTERVIEW_TYPES,
  LEVELS,
  NUM_QUESTIONS_OPTIONS,
  ROLES,
  type InterviewType,
  type Level,
  type NewSession,
  type NumQuestions,
  type Role,
} from "../api/types";
import { LEVEL_LABELS, ROLE_LABELS, TYPE_HINTS, TYPE_LABELS } from "../lib/labels";

interface NewInterviewFormProps {
  onSubmit(input: NewSession): void;
  submitting: boolean;
  /** Motivo por el que no se puede empezar ahora (por ejemplo, un bloqueo temporal). */
  disabledReason?: string;
}

const QUESTION_OPTIONS: Record<NumQuestions, { title: string; detail: string }> = {
  1: { title: "Rápida", detail: "Una pregunta con su repregunta y la evaluación al final." },
  5: { title: "Completa", detail: "Cinco preguntas, cada una con su repregunta, y una evaluación al final." },
};

export function NewInterviewForm({ onSubmit, submitting, disabledReason }: NewInterviewFormProps) {
  const [role, setRole] = useState<Role>("Backend");
  const [level, setLevel] = useState<Level>("Junior");
  const [type, setType] = useState<InterviewType>("conceptos");
  const [numQuestions, setNumQuestions] = useState<NumQuestions>(1);

  const disabled = submitting || Boolean(disabledReason);

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (disabled) {
      return;
    }
    onSubmit({ role, level, interview_type: type, language: "es", num_questions: numQuestions });
  }

  return (
    <form className="card" onSubmit={handleSubmit} aria-labelledby="new-interview-title">
      <h2 id="new-interview-title">Nueva entrevista</h2>

      <div className="field-row">
        <div className="field">
          <label htmlFor="role">Rol</label>
          <select id="role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES.map((value) => (
              <option key={value} value={value}>
                {ROLE_LABELS[value]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="level">Nivel</label>
          <select id="level" value={level} onChange={(e) => setLevel(e.target.value as Level)}>
            {LEVELS.map((value) => (
              <option key={value} value={value}>
                {LEVEL_LABELS[value]}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="field">
        <label htmlFor="type">Tipo de entrevista</label>
        <select id="type" value={type} onChange={(e) => setType(e.target.value as InterviewType)}>
          {INTERVIEW_TYPES.map((value) => (
            <option key={value} value={value}>
              {TYPE_LABELS[value]}
            </option>
          ))}
        </select>
        <p className="hint">{TYPE_HINTS[type]}</p>
      </div>

      <fieldset className="field">
        <legend>Duración</legend>
        <div className="choice-row">
          {NUM_QUESTIONS_OPTIONS.map((value) => (
            <label key={value} className={`choice ${numQuestions === value ? "choice-selected" : ""}`}>
              <input
                type="radio"
                name="num_questions"
                value={value}
                checked={numQuestions === value}
                onChange={() => setNumQuestions(value)}
              />
              <span className="choice-title">
                {QUESTION_OPTIONS[value].title} ({value} {value === 1 ? "pregunta" : "preguntas"})
              </span>
              <span className="hint">{QUESTION_OPTIONS[value].detail}</span>
            </label>
          ))}
        </div>
      </fieldset>

      {disabledReason && <p className="hint">{disabledReason}</p>}
      <button type="submit" className="btn btn-primary" disabled={disabled}>
        {submitting ? "Preparando la primera pregunta…" : "Comenzar entrevista"}
      </button>
    </form>
  );
}
