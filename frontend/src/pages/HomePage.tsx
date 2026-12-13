import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useApi } from "../api/ApiContext";
import { ApiError } from "../api/errors";
import type { NewSession, SessionSummary } from "../api/types";
import { ErrorBanner } from "../components/ErrorBanner";
import { NewInterviewForm } from "../components/NewInterviewForm";
import { SessionList } from "../components/SessionList";
import { useRestriction } from "../restriction/RestrictionContext";

const UNEXPECTED = "Ocurrió un error inesperado. Inténtalo de nuevo.";

function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : UNEXPECTED;
}

const isRestriction = (error: unknown) => error instanceof ApiError && error.isRestriction;

export function HomePage() {
  const api = useApi();
  const navigate = useNavigate();
  const { restriction } = useRestriction();

  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<{ message: string; restriction: boolean } | null>(null);

  const loadSessions = useCallback(async () => {
    setListError(null);
    try {
      setSessions(await api.listSessions());
    } catch (error) {
      setListError(messageOf(error));
    }
  }, [api]);

  useEffect(() => {
    void loadSessions();
  }, [loadSessions]);

  async function handleCreate(input: NewSession) {
    setCreating(true);
    setCreateError(null);
    try {
      const created = await api.createSession(input);
      navigate(`/interview/${created.session_id}`);
    } catch (error) {
      setCreateError({ message: messageOf(error), restriction: isRestriction(error) });
      setCreating(false);
    }
  }

  return (
    <main className="page">
      <NewInterviewForm
        onSubmit={handleCreate}
        submitting={creating}
        disabledReason={restriction ? "No puedes empezar otra entrevista hasta que termine la restricción." : undefined}
      />
      {/* Las restricciones activas ya se muestran en el aviso global con su cuenta atrás. */}
      {createError && !(createError.restriction && restriction) && (
        <ErrorBanner message={createError.message} onDismiss={() => setCreateError(null)} />
      )}

      <section className="card" aria-labelledby="history-title">
        <h2 id="history-title">Tus entrevistas</h2>
        {listError && <ErrorBanner message={listError} onRetry={() => void loadSessions()} />}
        {sessions === null && !listError && <p role="status">Cargando tus entrevistas…</p>}
        {sessions !== null && <SessionList sessions={sessions} />}
      </section>
    </main>
  );
}
