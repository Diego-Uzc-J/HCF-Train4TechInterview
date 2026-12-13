import { formatDuration } from "../lib/labels";
import { useRestriction } from "../restriction/RestrictionContext";

const TEXT = {
  blocked: "Tu acceso está restringido temporalmente por enviar mensajes que no están permitidos.",
  rate_limited: "Has alcanzado el límite de uso por hora.",
} as const;

/** Aviso global con cuenta atrás cuando hay un bloqueo o un límite de uso activo. */
export function RestrictionBanner() {
  const { restriction } = useRestriction();
  if (!restriction) {
    return null;
  }
  return (
    <div className="banner banner-warning" role="alert">
      <p>
        {TEXT[restriction.kind]} Podrás volver a intentarlo en{" "}
        {/* La cuenta atrás cambia cada segundo: no se anuncia para no saturar al lector de pantalla. */}
        <strong aria-live="off" data-testid="restriction-countdown">
          {formatDuration(restriction.remainingSeconds)}
        </strong>
        .
      </p>
    </div>
  );
}
