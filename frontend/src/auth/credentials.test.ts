import { GetCredentialsForIdentityCommand, GetIdCommand } from "@aws-sdk/client-cognito-identity";
import { describe, expect, it, vi } from "vitest";

import { CredentialsProvider, type IdentityClient } from "./credentials";

const POOL = "us-east-2_AbCdEf";
const LOGINS_KEY = `cognito-idp.us-east-2.amazonaws.com/${POOL}`;

function setup({ lifetimeMs = 3_600_000 }: { lifetimeMs?: number } = {}) {
  let clock = 1_000_000;
  let issued = 0;
  const send = vi.fn(async (command: unknown) => {
    if (command instanceof GetIdCommand) {
      return { IdentityId: "us-east-2:identidad-1" };
    }
    issued += 1;
    return {
      Credentials: {
        AccessKeyId: `AKIA${issued}`,
        SecretKey: `secret${issued}`,
        SessionToken: `token${issued}`,
        Expiration: new Date(clock + lifetimeMs),
      },
    };
  });
  const getIdToken = vi.fn().mockResolvedValue("id-token-jwt");
  const provider = new CredentialsProvider({
    region: "us-east-2",
    identityPoolId: "us-east-2:pool",
    userPoolId: POOL,
    getIdToken,
    client: { send } as unknown as IdentityClient,
    now: () => clock,
  });
  return { provider, send, getIdToken, advance: (ms: number) => (clock += ms), commands: () => send.mock.calls.map((c) => c[0]) };
}

describe("CredentialsProvider", () => {
  it("obtiene la identidad y las credenciales con el ID token del User Pool", async () => {
    const { provider, commands } = setup();
    const creds = await provider.get();

    expect(creds).toMatchObject({ accessKeyId: "AKIA1", secretAccessKey: "secret1", sessionToken: "token1" });
    const [getId, getCreds] = commands() as [GetIdCommand, GetCredentialsForIdentityCommand];
    expect(getId).toBeInstanceOf(GetIdCommand);
    expect(getId.input).toEqual({ IdentityPoolId: "us-east-2:pool", Logins: { [LOGINS_KEY]: "id-token-jwt" } });
    expect(getCreds.input).toEqual({ IdentityId: "us-east-2:identidad-1", Logins: { [LOGINS_KEY]: "id-token-jwt" } });
  });

  it("reutiliza las credenciales mientras falte tiempo para que caduquen", async () => {
    const { provider, send, advance } = setup();
    await provider.get();
    advance(30 * 60_000);
    await provider.get();
    expect(send).toHaveBeenCalledTimes(2); // GetId + GetCredentialsForIdentity, una sola vez
  });

  it("las renueva 5 minutos antes de que caduquen", async () => {
    const { provider, advance } = setup();
    const first = await provider.get();
    advance(55 * 60_000 + 1); // quedan menos de 5 minutos
    const second = await provider.get();
    expect(second.accessKeyId).not.toBe(first.accessKeyId);
  });

  it("no vuelve a pedir la identidad al renovar", async () => {
    const { provider, commands, advance } = setup();
    await provider.get();
    advance(58 * 60_000);
    await provider.get();
    const names = commands().map((c) => (c as object).constructor.name);
    expect(names).toEqual(["GetIdCommand", "GetCredentialsForIdentityCommand", "GetCredentialsForIdentityCommand"]);
  });

  it("force pide credenciales nuevas aunque las actuales sigan vigentes", async () => {
    const { provider } = setup();
    const first = await provider.get();
    const forced = await provider.get(true);
    expect(forced.accessKeyId).not.toBe(first.accessKeyId);
  });

  it("agrupa las peticiones simultáneas en una sola llamada", async () => {
    const { provider, send } = setup();
    const results = await Promise.all([provider.get(), provider.get(), provider.get()]);
    expect(new Set(results.map((r) => r.accessKeyId)).size).toBe(1);
    expect(send).toHaveBeenCalledTimes(2);
  });

  it("clear olvida identidad y credenciales (cierre de sesión)", async () => {
    const { provider, commands } = setup();
    await provider.get();
    provider.clear();
    await provider.get();
    const names = commands().map((c) => (c as object).constructor.name);
    expect(names.filter((n) => n === "GetIdCommand")).toHaveLength(2);
  });

  it("un fallo no se queda guardado: la siguiente llamada vuelve a intentarlo", async () => {
    const { provider, getIdToken } = setup();
    getIdToken.mockRejectedValueOnce(new Error("sin sesión"));
    await expect(provider.get()).rejects.toThrow("sin sesión");
    await expect(provider.get()).resolves.toMatchObject({ accessKeyId: "AKIA1" });
  });

  it("falla si Cognito no devuelve credenciales completas", async () => {
    const provider = new CredentialsProvider({
      region: "us-east-2",
      identityPoolId: "p",
      userPoolId: POOL,
      getIdToken: async () => "t",
      client: {
        send: async (command: unknown) =>
          command instanceof GetIdCommand ? { IdentityId: "id" } : { Credentials: { AccessKeyId: "x" } },
      } as unknown as IdentityClient,
    });
    await expect(provider.get()).rejects.toThrow(/credenciales completas/);
  });

  it("falla si Cognito no devuelve la identidad", async () => {
    const provider = new CredentialsProvider({
      region: "us-east-2",
      identityPoolId: "p",
      userPoolId: POOL,
      getIdToken: async () => "t",
      client: { send: async () => ({}) } as unknown as IdentityClient,
    });
    await expect(provider.get()).rejects.toThrow(/identidad/);
  });
});
