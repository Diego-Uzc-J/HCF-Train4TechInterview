import type { CriterionKey, InterviewType, Level, Role, SessionStatus } from "../api/types";

export const ROLE_LABELS: Record<Role, string> = {
  Backend: "Backend",
  Frontend: "Frontend",
  DevOps: "DevOps",
  Data: "Datos",
  Cloud: "Cloud",
};

export const LEVEL_LABELS: Record<Level, string> = {
  Junior: "Junior",
  "Semi-Senior": "Semi-Senior",
  Senior: "Senior",
};

export const TYPE_LABELS: Record<InterviewType, string> = {
  conceptos: "Conceptos",
  diseno_sistemas: "Diseño de sistemas",
  coding: "Programación",
  troubleshooting: "Diagnóstico de fallos",
};

export const TYPE_HINTS: Record<InterviewType, string> = {
  conceptos: "Fundamentos y su aplicación práctica.",
  diseno_sistemas: "Arquitectura, escalabilidad y trade-offs.",
  coding: "Un problema que explicas paso a paso, sin escribir código extenso.",
  troubleshooting: "Diagnosticar un incidente en producción.",
};

export const CRITERION_LABELS: Record<CriterionKey, string> = {
  claridad: "Claridad",
  complejidad: "Complejidad",
  casos_borde: "Casos borde",
  comunicacion: "Comunicación",
};

export const CRITERION_HINTS: Record<CriterionKey, string> = {
  claridad: "Precisión y estructura de tus explicaciones.",
  complejidad: "Profundidad técnica y manejo de trade-offs.",
  casos_borde: "Casos límite, fallos y escala.",
  comunicacion: "Organización y cómo respondiste a las repreguntas.",
};

export const STATUS_LABELS: Record<SessionStatus, string> = {
  QUESTION_ASKED: "En curso",
  FOLLOWUP_ASKED: "En curso",
  COMPLETED: "Completada",
};

/** "Hace un momento", "12 dic 2026, 18:30"... en español, con la zona horaria del navegador. */
export function formatDate(iso: string, locale = "es"): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

/** Segundos a texto corto: "45 s", "12 min 05 s", "1 h 02 min". */
export function formatDuration(totalSeconds: number): string {
  const seconds = Math.max(0, Math.ceil(totalSeconds));
  if (seconds < 60) {
    return `${seconds} s`;
  }
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    return `${minutes} min ${String(seconds % 60).padStart(2, "0")} s`;
  }
  const hours = Math.floor(minutes / 60);
  return `${hours} h ${String(minutes % 60).padStart(2, "0")} min`;
}
