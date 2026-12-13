import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { useApi } from "../api/ApiContext";
import { ApiError, type ApiErrorKind } from "../api/errors";
import type { Evaluation, SessionDetail, SessionStatus, TurnView } from "../api/types";
import { AnswerForm } from "../components/AnswerForm";
import { ErrorBanner } from "../components/ErrorBanner";
import { EvaluationView } from "../components/EvaluationView";
import { Transcript } from "../components/Transcript";
import { LEVEL_LABELS, ROLE_LABELS, TYPE_LABELS } from "../lib/labels";
import { useRestriction } from "../restriction/RestrictionContext";

interface Interview {
  status: SessionStatus;
  title: string;
  currentQuestion: number;
  numQuestions: number;
  turns: TurnView[];
  evaluation: Evaluation | null;
}

function fromDetail(detail: SessionDetail): Interview {
  return {
    status: detail.status,
    title: `${ROLE_LABELS[detail.role]} · ${LEVEL_LABELS[detail.level]} · ${TYPE_LABELS[detail.interview_type]}`,
    currentQuestion: detail.current_question,
    numQuestions: detail.num_questions,
    turns: detail.turns,
    evaluation: detail.evaluation,
  };
}

type Load = { phase: "loading" } | { phase: "ready" } | { phase: "error"; message: string; retry: boolean };

/** Errores tras los que tiene sentido reenviar la misma respuesta con un botón. */
const RETRYABLE: ReadonlySet<ApiErrorKind> = new Set(["model", "network", "timeout", "server"]);

function isLastRound(interview: Interview): boolean {
  return interview.currentQuestion >= interview.numQuestions;
}

function progressLabel(interview: Interview): string {
  return interview.status === "COMPLETED"
    ? `Entrevista completada · ${interview.numQuestions} de ${interview.numQuestions}`
    : `Pregunta ${interview.currentQuestion} de ${interview.numQuestions}`;
}

function progressValue(interview: Interview): number {
  if (interview.status === "COMPLETED") {
    return interview.numQuestions;
  }
  return interview.currentQuestion - 1 + (interview.status === "FOLLOWUP_ASKED" ? 0.5 : 0);
}

export function InterviewPage() {
  const { id = "" } = useParams<{ id: string }>();
  const api = useApi();
  const { restriction } = useRestriction();

  const [load, setLoad] = useState<Load>({ phase: "loading" });
  const [interview, setInterview] = useState<Interview | null>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const sendingRef = useRef(false);

  const loadInterview = useCallback(async () => {
    setLoad({ phase: "loading" });
    try {
      setInterview(fromDetail(await api.getSession(id)));
      setLoad({ phase: "ready" });
    } catch (failure) {
      const apiError = failure instanceof ApiError ? failure : null;
      setLoad({
        phase: "error",
        message: apiError?.message ?? "Ocurrió un error inesperado. Inténtalo de nuevo.",
        retry: apiError?.kind !== "not_found",
      });
    }
  }, [api, id]);

  useEffect(() => {
    void loadInterview();
  }, [loadInterview]);

  async function submit() {
    if (!interview || sendingRef.current) {
      return;
    }
    const text = draft.trim();
    if (!text) {
      return;
    }
    sendingRef.current = true;
    // La respuesta pasa a la conversación y la caja queda vacía; si falla, se restaura.
    setSending(text);
    setDraft("");
    setError(null);

    const round = interview.currentQuestion;
    try {
      if (interview.status === "QUESTION_ASKED") {
        const reply = await api.answer(id, text);
        setInterview({
          ...interview,
          status: "FOLLOWUP_ASKED",
          turns: [
            ...interview.turns,
            { question_index: round, type: "ANSWER", text },
            { question_index: round, type: "FOLLOW_UP", text: reply.follow_up },
          ],
        });
      } else {
        const reply = await api.followUpAnswer(id, text);
        const turns: TurnView[] = [
          ...interview.turns,
          { question_index: round, type: "FOLLOWUP_ANSWER", text },
        ];
        if (reply.status === "COMPLETED") {
          setInterview({ ...interview, status: "COMPLETED", turns, evaluation: reply.evaluation });
        } else {
          setInterview({
            ...interview,
            status: "QUESTION_ASKED",
            currentQuestion: reply.question_number,
            turns: [...turns, { question_index: reply.question_number, type: "QUESTION", text: reply.question }],
          });
        }
      }
    } catch (failure) {
      // La respuesta escrita se devuelve a la caja para poder reenviarla o corregirla.
      setDraft(text);
      const apiError = failure instanceof ApiError ? failure : new ApiError("unknown", 0);
      setError(apiError);
      if (apiError.kind === "conflict") {
        void loadInterview();
      }
    } finally {
      sendingRef.current = false;
      setSending(null);
    }
  }

  if (load.phase === "loading" && !interview) {
    return (
      <main className="page">
        <p role="status">Cargando la entrevista…</p>
      </main>
    );
  }

  if (load.phase === "error" && !interview) {
    return (
      <main className="page">
        <ErrorBanner message={load.message} onRetry={load.retry ? () => void loadInterview() : undefined} />
        <p>
          <Link to="/">← Volver a mis entrevistas</Link>
        </p>
      </main>
    );
  }

  if (!interview) {
    return null;
  }

  const completed = interview.status === "COMPLETED";
  const last = isLastRound(interview);
  const awaitingFollowUp = interview.status === "FOLLOWUP_ASKED";

  let pendingLabel: string | undefined;
  if (sending) {
    if (!awaitingFollowUp) {
      pendingLabel = "El entrevistador está preparando una repregunta…";
    } else {
      pendingLabel = last
        ? "Evaluando tu entrevista. Puede tardar unos segundos…"
        : "Preparando la siguiente pregunta…";
    }
  }

  const answerLabel = awaitingFollowUp ? "Tu respuesta a la repregunta" : "Tu respuesta a la pregunta";
  const submitLabel = !awaitingFollowUp
    ? "Enviar respuesta"
    : last
      ? "Enviar y ver mi evaluación"
      : "Enviar y continuar";

  return (
    <main className="page interview">
      <div className="interview-head">
        <Link to="/" className="back-link">
          ← Mis entrevistas
        </Link>
        <h1>{interview.title}</h1>
        <div className="progress">
          <p className="progress-label" data-testid="progress-label" aria-live="polite">
            {progressLabel(interview)}
          </p>
          <progress
            max={interview.numQuestions}
            value={progressValue(interview)}
            aria-label="Progreso de la entrevista"
          />
        </div>
      </div>

      <Transcript
        turns={interview.turns}
        totalQuestions={interview.numQuestions}
        pendingAnswer={sending}
        pendingLabel={pendingLabel}
      />

      {/* Las restricciones activas ya se muestran en el aviso global con su cuenta atrás. */}
      {error && !(error.isRestriction && restriction) && (
        <ErrorBanner
          message={error.message}
          onRetry={RETRYABLE.has(error.kind) ? () => void submit() : undefined}
          retryLabel="Reenviar mi respuesta"
          onDismiss={() => setError(null)}
        />
      )}

      {completed ? (
        <>
          {interview.evaluation ? (
            <EvaluationView evaluation={interview.evaluation} />
          ) : (
            <p role="status">Esta entrevista terminó, pero no se encontró su evaluación.</p>
          )}
          <p className="actions">
            <Link to="/" className="btn btn-primary">
              Nueva entrevista
            </Link>
          </p>
        </>
      ) : (
        <AnswerForm
          value={draft}
          onChange={setDraft}
          onSubmit={() => void submit()}
          sending={sending !== null}
          label={answerLabel}
          submitLabel={submitLabel}
          disabledReason={
            restriction ? "No puedes enviar respuestas hasta que termine la restricción." : undefined
          }
        />
      )}
    </main>
  );
}
