/**
 * Contrato con el backend (ver .kiro/specs/interview-copilot/design.md).
 * Los valores de los enums deben coincidir con backend/app/models/enums.py:
 * una prueba (contract.test.ts) lo comprueba leyendo ese archivo.
 */

export const ROLES = ["Backend", "Frontend", "DevOps", "Data", "Cloud"] as const;
export const LEVELS = ["Junior", "Semi-Senior", "Senior"] as const;
export const INTERVIEW_TYPES = ["conceptos", "diseno_sistemas", "coding", "troubleshooting"] as const;
export const NUM_QUESTIONS_OPTIONS = [1, 5] as const;
export const SESSION_STATUSES = ["QUESTION_ASKED", "FOLLOWUP_ASKED", "COMPLETED"] as const;
export const TURN_TYPES = ["QUESTION", "ANSWER", "FOLLOW_UP", "FOLLOWUP_ANSWER"] as const;

/** Longitud máxima de una respuesta; igual a `max_answer_chars` del backend. */
export const MAX_ANSWER_CHARS = 4000;

export type Role = (typeof ROLES)[number];
export type Level = (typeof LEVELS)[number];
export type InterviewType = (typeof INTERVIEW_TYPES)[number];
export type NumQuestions = (typeof NUM_QUESTIONS_OPTIONS)[number];
export type SessionStatus = (typeof SESSION_STATUSES)[number];
export type TurnType = (typeof TURN_TYPES)[number];

export interface NewSession {
  role: Role;
  level: Level;
  interview_type: InterviewType;
  language: "es";
  num_questions: NumQuestions;
}

export interface SessionCreated {
  session_id: string;
  question: string;
  question_number: number;
  total_questions: number;
}

export interface SessionSummary {
  session_id: string;
  status: SessionStatus;
  role: Role;
  level: Level;
  interview_type: InterviewType;
  language: string;
  num_questions: number;
  current_question: number;
  created_at: string;
  updated_at: string;
}

export interface TurnView {
  question_index: number;
  type: TurnType;
  text: string;
  created_at?: string | null;
}

export interface CriterionScore {
  score: number;
  feedback: string;
}

export const CRITERIA = ["claridad", "complejidad", "casos_borde", "comunicacion"] as const;
export type CriterionKey = (typeof CRITERIA)[number];

export type Evaluation = Record<CriterionKey, CriterionScore> & {
  resumen: string;
  puntaje_global: number;
};

export interface SessionDetail extends SessionSummary {
  turns: TurnView[];
  evaluation: Evaluation | null;
}

export interface FollowUp {
  follow_up: string;
}

/** Respuesta de /follow-up-answer: la siguiente pregunta o la evaluación final. */
export type FollowUpAnswerResult =
  | { status: "QUESTION_ASKED"; question: string; question_number: number; total_questions: number }
  | { status: "COMPLETED"; evaluation: Evaluation };

/** Operaciones de la API que usa la interfaz. Los componentes dependen de esta interfaz. */
export interface Api {
  createSession(input: NewSession): Promise<SessionCreated>;
  listSessions(): Promise<SessionSummary[]>;
  getSession(sessionId: string): Promise<SessionDetail>;
  answer(sessionId: string, answer: string): Promise<FollowUp>;
  followUpAnswer(sessionId: string, answer: string): Promise<FollowUpAnswerResult>;
}
