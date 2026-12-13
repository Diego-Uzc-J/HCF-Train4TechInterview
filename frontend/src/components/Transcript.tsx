import { useEffect, useRef } from "react";

import type { TurnType, TurnView } from "../api/types";

interface TranscriptProps {
  turns: TurnView[];
  totalQuestions: number;
  /** Respuesta enviada que aún espera contestación (se muestra al instante). */
  pendingAnswer?: string | null;
  /** Texto del indicador mientras el entrevistador responde. */
  pendingLabel?: string;
}

const ASSISTANT: ReadonlySet<TurnType> = new Set(["QUESTION", "FOLLOW_UP"]);

function speaker(turn: TurnView, total: number): string {
  switch (turn.type) {
    case "QUESTION":
      return `Pregunta ${turn.question_index} de ${total}`;
    case "FOLLOW_UP":
      return "Repregunta";
    default:
      return "Tu respuesta";
  }
}

/** Conversación de la entrevista. Todo el texto se muestra como texto plano, nunca como HTML. */
export function Transcript({ turns, totalQuestions, pendingAnswer, pendingLabel }: TranscriptProps) {
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // scrollIntoView no existe en todos los entornos de prueba.
    endRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns.length, pendingAnswer]);

  return (
    <div className="transcript" role="log" aria-label="Conversación de la entrevista" aria-live="polite">
      {turns.map((turn, index) => {
        const fromInterviewer = ASSISTANT.has(turn.type);
        return (
          <article
            key={`${turn.question_index}-${turn.type}-${index}`}
            className={`bubble ${fromInterviewer ? "bubble-interviewer" : "bubble-user"}`}
          >
            <header>{speaker(turn, totalQuestions)}</header>
            <p>{turn.text}</p>
          </article>
        );
      })}
      {pendingAnswer && (
        <article className="bubble bubble-user bubble-pending">
          <header>Tu respuesta</header>
          <p>{pendingAnswer}</p>
        </article>
      )}
      {pendingLabel && (
        <p className="typing" role="status">
          <span className="typing-dots" aria-hidden="true" />
          {pendingLabel}
        </p>
      )}
      <div ref={endRef} />
    </div>
  );
}
