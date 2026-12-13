/** Configuración de la aplicación, leída de las variables VITE_* (ver .env.example). */

export interface AppConfig {
  apiUrl: string;
  region: string;
  userPoolId: string;
  userPoolClientId: string;
  identityPoolId: string;
}

export class ConfigError extends Error {
  readonly missing: string[];

  constructor(missing: string[]) {
    super(`Faltan variables de entorno: ${missing.join(", ")}`);
    this.name = "ConfigError";
    this.missing = missing;
  }
}

type Env = Partial<Record<string, string | undefined>>;

const REQUIRED = {
  apiUrl: "VITE_API_URL",
  region: "VITE_AWS_REGION",
  userPoolId: "VITE_USER_POOL_ID",
  userPoolClientId: "VITE_USER_POOL_CLIENT_ID",
  identityPoolId: "VITE_IDENTITY_POOL_ID",
} as const satisfies Record<keyof AppConfig, string>;

/** Valida y devuelve la configuración. Lanza ConfigError con las variables que faltan. */
export function loadConfig(env: Env = import.meta.env as Env): AppConfig {
  const missing: string[] = [];
  const values = {} as Record<keyof AppConfig, string>;
  for (const [key, name] of Object.entries(REQUIRED) as [keyof AppConfig, string][]) {
    const value = env[name]?.trim();
    if (value) {
      values[key] = value;
    } else {
      missing.push(name);
    }
  }
  if (missing.length > 0) {
    throw new ConfigError(missing);
  }
  return { ...values, apiUrl: values.apiUrl.replace(/\/+$/, "") };
}
