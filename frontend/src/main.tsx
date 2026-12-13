import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import { App } from "./App";
import { AuthProvider } from "./auth/AuthContext";
import { CognitoAuthService } from "./auth/cognito";
import { ConfigError, loadConfig } from "./config";
import { RestrictionProvider } from "./restriction/RestrictionContext";
import "./styles.css";

const root = createRoot(document.getElementById("root") as HTMLElement);

try {
  const config = loadConfig();
  const service = new CognitoAuthService(config);
  root.render(
    <StrictMode>
      <BrowserRouter>
        <AuthProvider service={service}>
          <RestrictionProvider>
            <App config={config} />
          </RestrictionProvider>
        </AuthProvider>
      </BrowserRouter>
    </StrictMode>,
  );
} catch (error) {
  const missing = error instanceof ConfigError ? error.missing : [];
  root.render(
    <main className="page">
      <div className="banner banner-error" role="alert">
        <h1>Falta la configuración</h1>
        <p>
          Genera <code>frontend/.env.local</code> con <code>.venv/bin/python scripts/write_frontend_env.py</code>
          {missing.length > 0 && (
            <>
              {" "}
              (faltan: <code>{missing.join(", ")}</code>)
            </>
          )}
          .
        </p>
      </div>
    </main>,
  );
}
