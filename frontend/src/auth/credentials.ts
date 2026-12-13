import {
  CognitoIdentityClient,
  GetCredentialsForIdentityCommand,
  GetIdCommand,
} from "@aws-sdk/client-cognito-identity";

export interface AwsCredentials {
  accessKeyId: string;
  secretAccessKey: string;
  sessionToken: string;
  /** Instante de caducidad, en milisegundos desde la época. */
  expiresAt: number;
}

/** Subconjunto del cliente de Cognito Identity que usamos (permite sustituirlo en las pruebas). */
export interface IdentityClient {
  send(command: GetIdCommand): Promise<{ IdentityId?: string }>;
  send(command: GetCredentialsForIdentityCommand): Promise<{
    Credentials?: {
      AccessKeyId?: string;
      SecretKey?: string;
      SessionToken?: string;
      Expiration?: Date;
    };
  }>;
}

export interface CredentialsProviderOptions {
  region: string;
  identityPoolId: string;
  userPoolId: string;
  /** Devuelve un ID token vigente del User Pool (renovándolo si hace falta). */
  getIdToken: () => Promise<string>;
  client?: IdentityClient;
  now?: () => number;
  /** Se renueva con esta antelación respecto a la caducidad. */
  refreshMarginMs?: number;
}

/**
 * Obtiene credenciales temporales del Identity Pool a partir del ID token del User Pool.
 *
 * Las guarda solo en memoria (nunca en localStorage), las renueva poco antes de que caduquen
 * y agrupa las peticiones simultáneas en una sola llamada.
 */
export class CredentialsProvider {
  private readonly options: CredentialsProviderOptions;
  private readonly client: IdentityClient;
  private readonly now: () => number;
  private readonly refreshMarginMs: number;
  private cached: AwsCredentials | null = null;
  private identityId: string | null = null;
  private inflight: Promise<AwsCredentials> | null = null;

  constructor(options: CredentialsProviderOptions) {
    this.options = options;
    this.client = options.client ?? (new CognitoIdentityClient({ region: options.region }) as IdentityClient);
    this.now = options.now ?? (() => Date.now());
    this.refreshMarginMs = options.refreshMarginMs ?? 5 * 60_000;
  }

  async get(force = false): Promise<AwsCredentials> {
    if (!force && this.cached && this.cached.expiresAt - this.now() > this.refreshMarginMs) {
      return this.cached;
    }
    if (!this.inflight) {
      this.inflight = this.fetchCredentials().finally(() => {
        this.inflight = null;
      });
    }
    return this.inflight;
  }

  /** Olvida todo lo guardado (al cerrar sesión). */
  clear(): void {
    this.cached = null;
    this.identityId = null;
    this.inflight = null;
  }

  private async fetchCredentials(): Promise<AwsCredentials> {
    const idToken = await this.options.getIdToken();
    const logins = {
      [`cognito-idp.${this.options.region}.amazonaws.com/${this.options.userPoolId}`]: idToken,
    };

    if (!this.identityId) {
      const id = await this.client.send(
        new GetIdCommand({ IdentityPoolId: this.options.identityPoolId, Logins: logins }),
      );
      if (!id.IdentityId) {
        throw new Error("Cognito no devolvió una identidad");
      }
      this.identityId = id.IdentityId;
    }

    const result = await this.client.send(
      new GetCredentialsForIdentityCommand({ IdentityId: this.identityId, Logins: logins }),
    );
    const raw = result.Credentials;
    if (!raw?.AccessKeyId || !raw.SecretKey || !raw.SessionToken || !raw.Expiration) {
      throw new Error("Cognito no devolvió credenciales completas");
    }
    this.cached = {
      accessKeyId: raw.AccessKeyId,
      secretAccessKey: raw.SecretKey,
      sessionToken: raw.SessionToken,
      expiresAt: raw.Expiration.getTime(),
    };
    return this.cached;
  }
}
