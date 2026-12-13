import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";

import { ApiProvider } from "../api/ApiContext";
import type { Api, Evaluation, SessionDetail, SessionSummary } from "../api/types";
import { AuthProvider } from "../auth/AuthContext";
import type { AuthService } from "../auth/cognito";
import { RestrictionProvider } from "../restriction/RestrictionContext";

export type MockedApi = { [K in keyof Api]: ReturnType<typeof vi.fn<Api[K]>> };

export function fakeApi(overrides: Partial<Api> = {}): MockedApi {
  return {
    createSession: vi.fn(),
    listSessions: vi.fn().mockResolvedValue([]),
    getSession: vi.fn(),
    answer: vi.fn(),
    followUpAnswer: vi.fn(),
    ...overrides,
  } as MockedApi;
}

export type MockedAuth = AuthService & { [K in keyof AuthService]: ReturnType<typeof vi.fn> };

export function fakeAuth(overrides: Partial<AuthService> = {}): MockedAuth {
  return {
    restore: vi.fn().mockResolvedValue(null),
    signIn: vi.fn().mockResolvedValue({ email: "ana@example.com" }),
    signUp: vi.fn().mockResolvedValue(undefined),
    confirmSignUp: vi.fn().mockResolvedValue(undefined),
    resendCode: vi.fn().mockResolvedValue(undefined),
    signOut: vi.fn(),
    get: vi.fn().mockResolvedValue({
      accessKeyId: "AKIATEST",
      secretAccessKey: "secret",
      sessionToken: "token",
      expiresAt: Date.now() + 3_600_000,
    }),
    ...overrides,
  } as MockedAuth;
}

export function evaluation(overrides: Partial<Evaluation> = {}): Evaluation {
  return {
    claridad: { score: 8, feedback: "Explicaste con claridad la arquitectura." },
    complejidad: { score: 7, feedback: "Faltó hablar de trade-offs de consistencia." },
    casos_borde: { score: 5, feedback: "No mencionaste fallos parciales." },
    comunicacion: { score: 9, feedback: "Respuestas muy bien organizadas." },
    resumen: "Buen desempeño general. Prioriza los casos borde.",
    puntaje_global: 7.3,
    ...overrides,
  };
}

export function summary(overrides: Partial<SessionSummary> = {}): SessionSummary {
  return {
    session_id: "a".repeat(32),
    status: "QUESTION_ASKED",
    role: "Backend",
    level: "Senior",
    interview_type: "diseno_sistemas",
    language: "es",
    num_questions: 5,
    current_question: 2,
    created_at: "2026-12-12T18:30:00Z",
    updated_at: "2026-12-12T18:45:00Z",
    ...overrides,
  };
}

export function detail(overrides: Partial<SessionDetail> = {}): SessionDetail {
  return {
    ...summary({ num_questions: 1, current_question: 1 }),
    turns: [{ question_index: 1, type: "QUESTION", text: "¿Cómo diseñarías una cola con reintentos?" }],
    evaluation: null,
    ...overrides,
  };
}

interface RenderOptions {
  api?: Api;
  auth?: AuthService;
  route?: string;
  now?: () => number;
  /** Rutas propias. Por defecto, `ui` se muestra en `/` y en `/interview/:id`. */
  routes?: ReactElement;
}

/** Renderiza con todos los proveedores. La ruta de la entrevista es `/interview/:id`. */
export function renderApp(
  ui: ReactElement,
  { api = fakeApi(), auth = fakeAuth(), route = "/", now, routes }: RenderOptions = {},
) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider service={auth}>
        <RestrictionProvider now={now}>
          <ApiProvider api={api}>
            {routes ?? (
              <Routes>
                <Route path="/" element={ui} />
                <Route path="/interview/:id" element={ui} />
                <Route path="*" element={<p>otra ruta</p>} />
              </Routes>
            )}
          </ApiProvider>
        </RestrictionProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}
