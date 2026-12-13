import { useState, type FormEvent } from "react";

import { useAuth } from "../auth/AuthContext";
import { AuthError, PASSWORD_HINT, isValidEmail, missingPasswordRules, toAuthError } from "../auth/errors";
import { ErrorBanner } from "../components/ErrorBanner";

type Mode = "login" | "register" | "confirm";

const TITLES: Record<Mode, string> = {
  login: "Inicia sesión",
  register: "Crea tu cuenta",
  confirm: "Verifica tu correo",
};

export function LoginPage() {
  const { service, signIn } = useAuth();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function switchMode(next: Mode) {
    setMode(next);
    setError(null);
    setInfo(null);
    setCode("");
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      const authError = toAuthError(failure);
      if (authError.code === "not_confirmed") {
        setMode("confirm");
        setInfo(authError.message);
      } else {
        setError(authError.message);
      }
    } finally {
      setBusy(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy) {
      return;
    }
    if (!isValidEmail(email)) {
      setError(new AuthError("invalid_email").message);
      return;
    }

    if (mode !== "confirm" && password === "") {
      setError("Escribe tu contraseña.");
      return;
    }

    if (mode === "login") {
      void run(() => signIn(email, password));
    } else if (mode === "register") {
      const missing = missingPasswordRules(password);
      if (missing.length > 0) {
        setError(`La contraseña necesita ${missing.join(", ")}.`);
        return;
      }
      void run(async () => {
        await service.signUp(email, password);
        setMode("confirm");
        setInfo(`Te enviamos un código de verificación a ${email.trim()}.`);
      });
    } else {
      void run(async () => {
        await service.confirmSignUp(email, code);
        // Se llega aquí con la contraseña ya escrita (registro o inicio de sesión), así que
        // se entra directamente. Si esto falla, la cuenta ya está verificada y puede entrar a mano.
        await signIn(email, password);
      });
    }
  }

  function handleResend() {
    void run(async () => {
      await service.resendCode(email);
      setInfo(`Enviamos un nuevo código a ${email.trim()}.`);
    });
  }

  return (
    <main className="auth-page">
      <div className="card auth-card">
        <h1>Copiloto de Entrevistas Técnicas</h1>
        <p className="lead">Practica con un entrevistador de IA y recibe una evaluación detallada.</p>

        <h2>{TITLES[mode]}</h2>
        <form onSubmit={handleSubmit} noValidate>
          <div className="field">
            <label htmlFor="email">Correo electrónico</label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={busy || mode === "confirm"}
              required
            />
          </div>

          {mode !== "confirm" && (
            <div className="field">
              <label htmlFor="password">Contraseña</label>
              <input
                id="password"
                type="password"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={busy}
                required
              />
              {mode === "register" && <p className="hint">{PASSWORD_HINT}</p>}
            </div>
          )}

          {mode === "confirm" && (
            <div className="field">
              <label htmlFor="code">Código de verificación</label>
              <input
                id="code"
                inputMode="numeric"
                autoComplete="one-time-code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                disabled={busy}
                required
              />
            </div>
          )}

          {info && (
            <p className="banner banner-info" role="status">
              {info}
            </p>
          )}
          {error && <ErrorBanner message={error} />}

          <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
            {busy ? "Un momento…" : mode === "login" ? "Entrar" : mode === "register" ? "Crear cuenta" : "Verificar"}
          </button>
        </form>

        <div className="auth-links">
          {mode === "login" && (
            <button type="button" className="link" onClick={() => switchMode("register")}>
              Crear una cuenta
            </button>
          )}
          {mode === "register" && (
            <button type="button" className="link" onClick={() => switchMode("login")}>
              Ya tengo cuenta
            </button>
          )}
          {mode === "confirm" && (
            <>
              <button type="button" className="link" onClick={handleResend} disabled={busy}>
                Reenviar código
              </button>
              <button type="button" className="link" onClick={() => switchMode("login")}>
                Volver a iniciar sesión
              </button>
            </>
          )}
        </div>
      </div>
    </main>
  );
}
