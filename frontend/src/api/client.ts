import { AwsClient } from "aws4fetch";

import type { AwsCredentials } from "../auth/credentials";
import { ApiError, errorFromResponse } from "./errors";
import type {
  Api,
  FollowUp,
  FollowUpAnswerResult,
  NewSession,
  SessionCreated,
  SessionDetail,
  SessionSummary,
} from "./types";

export interface CredentialSource {
  /** Credenciales temporales vigentes. Con `force`, pide unas nuevas. */
  get(force?: boolean): Promise<AwsCredentials>;
}

export interface ApiClientOptions {
  baseUrl: string;
  region: string;
  credentials: CredentialSource;
  /** Se llama cuando las credenciales no sirven ni tras renovarlas: hay que iniciar sesión otra vez. */
  onUnauthenticated?: () => void;
  /** Se llama con los errores que dejan al usuario sin poder operar un tiempo (bloqueo y límites). */
  onRestriction?: (error: ApiError) => void;
  fetchImpl?: typeof fetch;
  /** API Gateway corta a los 29 s; se espera un poco más para recibir su error en vez de abortar antes. */
  timeoutMs?: number;
}

type Method = "GET" | "POST";

/**
 * Cliente HTTP de la API. Firma cada petición con SigV4 (servicio `execute-api`) usando las
 * credenciales temporales del Identity Pool.
 *
 * No reintenta solo, salvo una vez cuando API Gateway rechaza la firma (credenciales caducadas):
 * un 429, un 502 o un 400 consumen cupo o pueden tener efectos, y decide la persona usuaria.
 */
export class ApiClient implements Api {
  private readonly baseUrl: string;
  private readonly region: string;
  private readonly credentials: CredentialSource;
  private readonly onUnauthenticated?: () => void;
  private readonly onRestriction?: (error: ApiError) => void;
  private readonly fetchImpl: typeof fetch;
  private readonly timeoutMs: number;

  constructor(options: ApiClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, "");
    this.region = options.region;
    this.credentials = options.credentials;
    this.onUnauthenticated = options.onUnauthenticated;
    this.onRestriction = options.onRestriction;
    this.fetchImpl = options.fetchImpl ?? ((input, init) => fetch(input, init));
    this.timeoutMs = options.timeoutMs ?? 35_000;
  }

  createSession(input: NewSession): Promise<SessionCreated> {
    return this.request("POST", "/sessions", input);
  }

  async listSessions(): Promise<SessionSummary[]> {
    const result = await this.request<{ sessions: SessionSummary[] }>("GET", "/sessions");
    return result.sessions;
  }

  getSession(sessionId: string): Promise<SessionDetail> {
    return this.request("GET", `/sessions/${encodeURIComponent(sessionId)}`);
  }

  answer(sessionId: string, answer: string): Promise<FollowUp> {
    return this.request("POST", `/sessions/${encodeURIComponent(sessionId)}/answer`, { answer });
  }

  followUpAnswer(sessionId: string, answer: string): Promise<FollowUpAnswerResult> {
    return this.request("POST", `/sessions/${encodeURIComponent(sessionId)}/follow-up-answer`, { answer });
  }

  private async request<T>(method: Method, path: string, body?: unknown): Promise<T> {
    try {
      return await this.send<T>(method, path, body, false);
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.kind === "unauthenticated") {
          this.onUnauthenticated?.();
        } else if (error.isRestriction) {
          this.onRestriction?.(error);
        }
      }
      throw error;
    }
  }

  private async send<T>(method: Method, path: string, body: unknown, isRetry: boolean): Promise<T> {
    const credentials = await this.credentials.get(isRetry);
    const signer = new AwsClient({
      accessKeyId: credentials.accessKeyId,
      secretAccessKey: credentials.secretAccessKey,
      sessionToken: credentials.sessionToken,
      service: "execute-api",
      region: this.region,
    });

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    let response: Response;
    try {
      // `sign` firma sin enviar; así el reintento automático de aws4fetch (hasta 10 veces con 429
      // y 5xx) no se activa y cada petición se envía una sola vez.
      const signed = await signer.sign(`${this.baseUrl}${path}`, {
        method,
        headers: { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
      response = await this.fetchImpl(signed);
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        throw new ApiError("timeout", 0);
      }
      throw new ApiError("network", 0);
    } finally {
      clearTimeout(timer);
    }

    if (response.ok) {
      return (await response.json()) as T;
    }

    const apiError = errorFromResponse(response.status, await readBody(response), response.headers.get("Retry-After"));
    // API Gateway rechazó la firma: puede haber caducado. Se renueva una sola vez y se reintenta.
    if (apiError.kind === "unauthenticated" && !isRetry) {
      return this.send<T>(method, path, body, true);
    }
    throw apiError;
  }
}

async function readBody(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}
