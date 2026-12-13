import { useMemo } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import { ApiClient } from "./api/client";
import { ApiProvider } from "./api/ApiContext";
import type { Api } from "./api/types";
import { useAuth } from "./auth/AuthContext";
import { Header } from "./components/Header";
import { RestrictionBanner } from "./components/RestrictionBanner";
import type { AppConfig } from "./config";
import { HomePage } from "./pages/HomePage";
import { InterviewPage } from "./pages/InterviewPage";
import { LoginPage } from "./pages/LoginPage";
import { useRestriction } from "./restriction/RestrictionContext";

interface AppProps {
  config: AppConfig;
  /** Solo para pruebas: sustituye al cliente real de la API. */
  api?: Api;
}

export function App({ config, api }: AppProps) {
  const { status, service, signOut } = useAuth();
  const { report } = useRestriction();

  const client = useMemo<Api>(
    () =>
      api ??
      new ApiClient({
        baseUrl: config.apiUrl,
        region: config.region,
        credentials: service,
        onUnauthenticated: signOut,
        onRestriction: report,
      }),
    [api, config.apiUrl, config.region, service, signOut, report],
  );

  if (status === "loading") {
    return (
      <main className="page">
        <p role="status">Cargando…</p>
      </main>
    );
  }

  if (status === "signedOut") {
    return <LoginPage />;
  }

  return (
    <ApiProvider api={client}>
      <Header />
      <RestrictionBanner />
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/interview/:id" element={<InterviewPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </ApiProvider>
  );
}
