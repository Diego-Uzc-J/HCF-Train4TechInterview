import { Link } from "react-router-dom";

import type { SessionSummary } from "../api/types";
import { LEVEL_LABELS, ROLE_LABELS, TYPE_LABELS, formatDate } from "../lib/labels";

export function progressText(session: SessionSummary): string {
  if (session.status === "COMPLETED") {
    return `Completada · ${session.num_questions} ${session.num_questions === 1 ? "pregunta" : "preguntas"}`;
  }
  return `En curso · Pregunta ${session.current_question} de ${session.num_questions}`;
}

export function SessionList({ sessions }: { sessions: SessionSummary[] }) {
  if (sessions.length === 0) {
    return <p className="empty">Todavía no tienes entrevistas. Empieza la primera con el formulario.</p>;
  }
  return (
    <ul className="session-list">
      {sessions.map((session) => {
        const done = session.status === "COMPLETED";
        const title = `${ROLE_LABELS[session.role]} · ${LEVEL_LABELS[session.level]} · ${TYPE_LABELS[session.interview_type]}`;
        return (
          <li key={session.session_id} className="session-item">
            <div className="session-info">
              <span className="session-title">{title}</span>
              <span className="session-meta">
                <span className={`badge ${done ? "badge-done" : "badge-active"}`}>{progressText(session)}</span>
                <time dateTime={session.created_at}>{formatDate(session.created_at)}</time>
              </span>
            </div>
            <Link
              className="btn btn-small"
              to={`/interview/${session.session_id}`}
              aria-label={`${done ? "Ver resultados" : "Continuar"}: ${title}`}
            >
              {done ? "Ver resultados" : "Continuar"}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
