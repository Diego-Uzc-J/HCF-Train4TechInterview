import { describe, expect, it } from "vitest";

import { ConfigError, loadConfig } from "./config";

const FULL = {
  VITE_API_URL: "https://abc.execute-api.us-east-2.amazonaws.com/Prod",
  VITE_AWS_REGION: "us-east-2",
  VITE_USER_POOL_ID: "us-east-2_AbCdEf",
  VITE_USER_POOL_CLIENT_ID: "client123",
  VITE_IDENTITY_POOL_ID: "us-east-2:1111-2222",
};

describe("loadConfig", () => {
  it("devuelve la configuración completa", () => {
    expect(loadConfig(FULL)).toEqual({
      apiUrl: "https://abc.execute-api.us-east-2.amazonaws.com/Prod",
      region: "us-east-2",
      userPoolId: "us-east-2_AbCdEf",
      userPoolClientId: "client123",
      identityPoolId: "us-east-2:1111-2222",
    });
  });

  it("quita las barras finales de la URL de la API", () => {
    expect(loadConfig({ ...FULL, VITE_API_URL: "https://x.test/Prod///" }).apiUrl).toBe("https://x.test/Prod");
  });

  it("recorta espacios en los valores", () => {
    expect(loadConfig({ ...FULL, VITE_AWS_REGION: "  us-east-2 " }).region).toBe("us-east-2");
  });

  it("lista todas las variables que faltan", () => {
    const { VITE_API_URL: _a, VITE_IDENTITY_POOL_ID: _b, ...partial } = FULL;
    expect(() => loadConfig(partial)).toThrowError(ConfigError);
    try {
      loadConfig(partial);
    } catch (error) {
      expect((error as ConfigError).missing).toEqual(["VITE_API_URL", "VITE_IDENTITY_POOL_ID"]);
      expect((error as ConfigError).message).toContain("VITE_API_URL");
    }
  });

  it("trata los valores vacíos o en blanco como faltantes", () => {
    expect(() => loadConfig({ ...FULL, VITE_USER_POOL_ID: "   ", VITE_AWS_REGION: "" })).toThrowError(
      /VITE_AWS_REGION, VITE_USER_POOL_ID|VITE_USER_POOL_ID, VITE_AWS_REGION/,
    );
  });

  it("falla sin ninguna variable", () => {
    expect(() => loadConfig({})).toThrowError(ConfigError);
  });
});
