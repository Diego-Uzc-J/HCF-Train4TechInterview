import { CRITERIA, type Evaluation } from "../api/types";
import { CRITERION_HINTS, CRITERION_LABELS } from "../lib/labels";

/** Banda de desempeño según el puntaje (1 a 10). Se muestra con texto, no solo con color. */
export function scoreBand(score: number): { label: string; className: string } {
  if (score >= 9) return { label: "Excelente", className: "score-excellent" };
  if (score >= 7) return { label: "Sólido", className: "score-good" };
  if (score >= 5) return { label: "Aceptable", className: "score-fair" };
  return { label: "Por mejorar", className: "score-low" };
}

export function formatScore(value: number): string {
  return value.toLocaleString("es", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

export function EvaluationView({ evaluation }: { evaluation: Evaluation }) {
  const overall = scoreBand(evaluation.puntaje_global);
  return (
    <section className="card evaluation" aria-labelledby="evaluation-title">
      <h2 id="evaluation-title">Tu evaluación</h2>

      <div className={`overall ${overall.className}`}>
        <span className="overall-score" aria-label={`Puntaje global: ${formatScore(evaluation.puntaje_global)} de 10`}>
          {formatScore(evaluation.puntaje_global)}
          <small> / 10</small>
        </span>
        <span className="overall-band">{overall.label}</span>
      </div>

      <p className="summary">{evaluation.resumen}</p>

      <ul className="criteria">
        {CRITERIA.map((key) => {
          const { score, feedback } = evaluation[key];
          const band = scoreBand(score);
          return (
            <li key={key} className="criterion">
              <div className="criterion-head">
                <h3>{CRITERION_LABELS[key]}</h3>
                <span className={`criterion-score ${band.className}`}>
                  {score} / 10 · {band.label}
                </span>
              </div>
              <div
                className="bar"
                role="img"
                aria-label={`${CRITERION_LABELS[key]}: ${score} de 10`}
              >
                <div className={`bar-fill ${band.className}`} style={{ width: `${score * 10}%` }} />
              </div>
              <p className="hint">{CRITERION_HINTS[key]}</p>
              <p>{feedback}</p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
