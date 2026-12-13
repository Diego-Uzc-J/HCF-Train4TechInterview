import { describe, expect, it, vi } from "vitest";

import type { AwsCredentials } from "../auth/credentials";
import { ApiClient, type CredentialSource } from "./client";
import { ApiError } from "./errors";
import { detail, evaluation, summary } from "../test/helpers";

const CREDS: AwsCredentials = {
  accessKeyId: "AKIATESTKEY",
  secretAccessKey: "secretsecretsecret",
  sessionToken: "session-token-123",
  expiresAt: Date.now() + 3_600_000,
};
const BASE = "https://abc123.execute-api.us-east-2.amazonaws.com/Prod";

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

function setup(responses: (Response | Error)[], options: Partial<ConstructorParameters<typeof ApiClient>[0]> = {}) {
  const queue = [...responses];
  const requests: Request[] = [];
  const fetchImpl = vi.fn(async (input: RequestInfo | URL) => {
    requests.push(input as Request);
    const next = queue.shift();
    if (next instanceof Error) {
      throw next;
    }
    return next ?? json({});
  });
  const credentials: CredentialSource & { get: ReturnType<typeof vi.fn> } = {
    get: vi.fn().mockResolvedValue(CREDS),
  };
  const onUnauthenticated = vi.fn();
  const onRestriction = vi.fn();
  const client = new ApiClient({
    baseUrl: BASE,
    region: "us-east-2",
    credentials,
    fetchImpl: fetchImpl as unknown as typeof fetch,
    onUnauthenticated,
    onRestriction,
    ...options,
  });
  return { client, requests, fetchImpl, credentials, onUnauthenticated, onRestriction };
}

describe("firma SigV4", () => {
  it("firma con el servicio execute-api, la región, las credenciales y el token de sesión", async () => {
    const { client, requests } = setup([json({ sessions: [] })]);
    await client.listSessions();

    const [request] = requests;
    const auth = request!.headers.get("authorization")!;
    expect(auth).toMatch(/^AWS4-HMAC-SHA256 Credential=AKIATESTKEY\/\d{8}\/us-east-2\/execute-api\/aws4_request/);
    expect(auth).toContain("SignedHeaders=");
    expect(auth).toContain("x-amz-security-token");
    expect(auth).toMatch(/Signature=[0-9a-f]{64}$/);
    expect(request!.headers.get("x-amz-security-token")).toBe("session-token-123");
    expect(request!.headers.get("x-amz-date")).toMatch(/^\d{8}T\d{6}Z$/);
  });

  it("no envía la clave secreta en ninguna parte de la petición", async () => {
    const { client, requests } = setup([json({ sessions: [] })]);
    await client.listSessions();
    const dump = JSON.stringify([...requests[0]!.headers.entries()]) + requests[0]!.url;
    expect(dump).not.toContain("secretsecretsecret");
  });

  it("usa la URL base con el stage y la ruta", async () => {
    const { client, requests } = setup([json({ sessions: [] })]);
    await client.listSessions();
    expect(requests[0]!.url).toBe(`${BASE}/sessions`);
    expect(requests[0]!.method).toBe("GET");
  });

  it("acepta una URL base con barra final", async () => {
    const { client, requests } = setup([json({ sessions: [] })], { baseUrl: `${BASE}/` });
    await client.listSessions();
    expect(requests[0]!.url).toBe(`${BASE}/sessions`);
  });

  it("firma cada petición con unas credenciales pedidas en ese momento", async () => {
    const { client, credentials } = setup([json({ sessions: [] }), json({ sessions: [] })]);
    await client.listSessions();
    await client.listSessions();
    expect(credentials.get).toHaveBeenCalledTimes(2);
    expect(credentials.get).toHaveBeenNthCalledWith(1, false);
  });
});

describe("operaciones", () => {
  it("createSession envía el cuerpo JSON por POST", async () => {
    const created = { session_id: "s1", question: "¿Q?", question_number: 1, total_questions: 5 };
    const { client, requests } = setup([json(created, 201)]);
    const input = { role: "Backend", level: "Senior", interview_type: "coding", language: "es", num_questions: 5 } as const;

    expect(await client.createSession(input)).toEqual(created);

    expect(requests[0]!.method).toBe("POST");
    expect(requests[0]!.url).toBe(`${BASE}/sessions`);
    expect(requests[0]!.headers.get("content-type")).toBe("application/json");
    expect(await requests[0]!.clone().json()).toEqual(input);
  });

  it("listSessions devuelve la lista", async () => {
    const { client } = setup([json({ sessions: [summary()] })]);
    expect(await client.listSessions()).toEqual([summary()]);
  });

  it("getSession pide el detalle de esa sesión", async () => {
    const { client, requests } = setup([json(detail())]);
    expect(await client.getSession("abc")).toEqual(detail());
    expect(requests[0]!.url).toBe(`${BASE}/sessions/abc`);
  });

  it("answer envía { answer } a /answer", async () => {
    const { client, requests } = setup([json({ follow_up: "¿Y si falla?" })]);
    expect(await client.answer("abc", "Mi respuesta")).toEqual({ follow_up: "¿Y si falla?" });
    expect(requests[0]!.url).toBe(`${BASE}/sessions/abc/answer`);
    expect(await requests[0]!.clone().json()).toEqual({ answer: "Mi respuesta" });
  });

  it("followUpAnswer devuelve la siguiente pregunta o la evaluación", async () => {
    const next = { status: "QUESTION_ASKED", question: "¿Q2?", question_number: 2, total_questions: 5 };
    const { client, requests } = setup([json(next), json({ status: "COMPLETED", evaluation: evaluation() })]);

    expect(await client.followUpAnswer("abc", "r")).toEqual(next);
    expect(requests[0]!.url).toBe(`${BASE}/sessions/abc/follow-up-answer`);
    expect(await client.followUpAnswer("abc", "r")).toEqual({ status: "COMPLETED", evaluation: evaluation() });
  });

  it("codifica el id de sesión en la URL", async () => {
    const { client, requests } = setup([json(detail())]);
    await client.getSession("a/b?c");
    expect(requests[0]!.url).toBe(`${BASE}/sessions/a%2Fb%3Fc`);
  });

  it("firma bien un cuerpo con tildes y emojis", async () => {
    const { client, requests } = setup([json({ follow_up: "ok" })]);
    await client.answer("abc", "¿Cómo está el sistema? 🚀 ñandú");
    expect((await requests[0]!.clone().json()).answer).toBe("¿Cómo está el sistema? 🚀 ñandú");
    expect(requests[0]!.headers.get("authorization")).toContain("Signature=");
  });
});

describe("errores", () => {
  it.each([
    [400, { detail: "x" }, "guardrail"],
    [404, { detail: "x" }, "not_found"],
    [409, { detail: "x" }, "conflict"],
    [422, { detail: "x" }, "validation"],
    [502, { detail: "x" }, "model"],
    [500, { message: "Internal server error" }, "server"],
  ])("el estado %i da un ApiError de tipo %s", async (status, body, kind) => {
    const { client } = setup([json(body, status)]);
    await expect(client.listSessions()).rejects.toMatchObject({ name: "ApiError", kind, status });
  });

  it("nunca reintenta por su cuenta ante 429, 502 ni 5xx (cada intento gasta cupo)", async () => {
    for (const status of [429, 502, 500, 400]) {
      const { client, fetchImpl } = setup([json({ detail: "x" }, status, { "Retry-After": "30" })]);
      await expect(client.answer("a", "b")).rejects.toBeInstanceOf(ApiError);
      expect(fetchImpl).toHaveBeenCalledTimes(1);
    }
  });

  it("un 429 lleva Retry-After y avisa de la restricción", async () => {
    const { client, onRestriction } = setup([json({ detail: "x" }, 429, { "Retry-After": "1800" })]);
    const error = await client.createSession({} as never).catch((e: ApiError) => e);

    expect(error).toMatchObject({ kind: "rate_limited", retryAfter: 1800 });
    expect(onRestriction).toHaveBeenCalledTimes(1);
    expect(onRestriction).toHaveBeenCalledWith(error);
  });

  it("un bloqueo 403 con Retry-After avisa de la restricción", async () => {
    const { client, onRestriction, onUnauthenticated } = setup([
      json({ detail: "Acceso temporalmente restringido." }, 403, { "Retry-After": "3598" }),
    ]);
    await expect(client.listSessions()).rejects.toMatchObject({ kind: "blocked", retryAfter: 3598 });
    expect(onRestriction).toHaveBeenCalledTimes(1);
    expect(onUnauthenticated).not.toHaveBeenCalled();
  });

  it("los demás errores no avisan de restricciones ni de sesión caducada", async () => {
    for (const status of [400, 404, 409, 422, 502]) {
      const { client, onRestriction, onUnauthenticated } = setup([json({ detail: "x" }, status)]);
      await client.listSessions().catch(() => undefined);
      expect(onRestriction).not.toHaveBeenCalled();
      expect(onUnauthenticated).not.toHaveBeenCalled();
    }
  });

  it("un fallo de red se convierte en un error de red", async () => {
    const { client, fetchImpl } = setup([new TypeError("Failed to fetch")]);
    await expect(client.listSessions()).rejects.toMatchObject({ kind: "network", status: 0 });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("un cuerpo de error que no es JSON no rompe el cliente", async () => {
    const { client } = setup([new Response("<html>Bad gateway</html>", { status: 502 })]);
    await expect(client.listSessions()).rejects.toMatchObject({ kind: "model" });
  });

  it("aborta la petición y da un error de tiempo de espera", async () => {
    // Una petición que no responde hasta que se aborta.
    const fetchImpl = vi.fn(
      (input: RequestInfo | URL) =>
        new Promise<Response>((_resolve, reject) => {
          (input as Request).signal.addEventListener("abort", () =>
            reject(new DOMException("aborted", "AbortError")),
          );
        }),
    );
    const { client } = setup([], { fetchImpl: fetchImpl as unknown as typeof fetch, timeoutMs: 40 });

    await expect(client.listSessions()).rejects.toMatchObject({ kind: "timeout", status: 0 });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });
});

describe("credenciales caducadas (403 de API Gateway)", () => {
  const expired = () => json({ message: "The security token included in the request is expired" }, 403);

  it("renueva las credenciales una vez y reintenta", async () => {
    const { client, credentials, fetchImpl, onUnauthenticated } = setup([expired(), json({ sessions: [] })]);

    await expect(client.listSessions()).resolves.toEqual([]);

    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(credentials.get).toHaveBeenNthCalledWith(1, false);
    expect(credentials.get).toHaveBeenNthCalledWith(2, true); // fuerza credenciales nuevas
    expect(onUnauthenticated).not.toHaveBeenCalled();
  });

  it("si sigue fallando tras renovar, pide iniciar sesión de nuevo (una sola vez)", async () => {
    const { client, fetchImpl, onUnauthenticated } = setup([expired(), expired(), expired()]);

    await expect(client.listSessions()).rejects.toMatchObject({ kind: "unauthenticated" });

    expect(fetchImpl).toHaveBeenCalledTimes(2); // no hay bucle
    expect(onUnauthenticated).toHaveBeenCalledTimes(1);
  });

  it("un POST reintentado conserva su cuerpo", async () => {
    const { client, requests } = setup([expired(), json({ follow_up: "ok" })]);
    await client.answer("abc", "Mi respuesta");
    expect(await requests[1]!.clone().json()).toEqual({ answer: "Mi respuesta" });
  });

  it("si no se pueden obtener credenciales, el error se propaga sin enviar nada", async () => {
    const { client, credentials, fetchImpl } = setup([]);
    credentials.get.mockRejectedValue(new Error("sin sesión"));
    await expect(client.listSessions()).rejects.toThrow("sin sesión");
    expect(fetchImpl).not.toHaveBeenCalled();
  });
});
