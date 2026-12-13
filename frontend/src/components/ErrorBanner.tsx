interface ErrorBannerProps {
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
  onDismiss?: () => void;
}

/** Mensaje de error con rol `alert` para que los lectores de pantalla lo anuncien. */
export function ErrorBanner({ message, onRetry, retryLabel = "Reintentar", onDismiss }: ErrorBannerProps) {
  return (
    <div className="banner banner-error" role="alert">
      <p>{message}</p>
      {(onRetry || onDismiss) && (
        <div className="banner-actions">
          {onRetry && (
            <button type="button" className="btn btn-small" onClick={onRetry}>
              {retryLabel}
            </button>
          )}
          {onDismiss && (
            <button type="button" className="btn btn-small btn-ghost" onClick={onDismiss}>
              Cerrar
            </button>
          )}
        </div>
      )}
    </div>
  );
}
