import { CognitoAuth, UserAlreadyAuthenticatedException, type JWT } from "amazon-cognito-identity-js";

import type { AppConfig } from "../config";
import { CredentialsProvider, type AwsCredentials } from "./credentials";
import { AuthError, toAuthError } from "./errors";

export interface AuthUser {
  email: string;
}

/** Operaciones de cuenta que usa la interfaz. Las pruebas las sustituyen por un doble. */
export interface AuthService {
  /** Recupera la sesión guardada (si sigue vigente o se puede renovar). */
  restore(): Promise<AuthUser | null>;
  signIn(email: string, password: string): Promise<AuthUser>;
  signUp(email: string, password: string): Promise<void>;
  confirmSignUp(email: string, code: string): Promise<void>;
  resendCode(email: string): Promise<void>;
  signOut(): void;
  /** Credenciales temporales para firmar las peticiones a la API. Con `force`, pide unas nuevas. */
  get(force?: boolean): Promise<AwsCredentials>;
}

const normalize = (email: string) => email.trim().toLowerCase();

function userFromToken(idToken: JWT): AuthUser {
  const email = idToken.payload.email;
  return { email: typeof email === "string" ? email : "" };
}

/**
 * Implementación con Amazon Cognito (SRP: la contraseña no viaja a Cognito).
 *
 * Los tokens se guardan donde decide la biblioteca (localStorage por defecto), de modo que la
 * sesión sobrevive a recargar la página. Las credenciales AWS temporales, en cambio, solo viven
 * en memoria (ver CredentialsProvider).
 */
export class CognitoAuthService implements AuthService {
  private readonly auth: CognitoAuth;
  private readonly credentials: CredentialsProvider;

  constructor(config: AppConfig, auth?: CognitoAuth) {
    this.auth =
      auth ??
      new CognitoAuth({
        userPoolId: config.userPoolId,
        clientId: config.userPoolClientId,
        region: config.region,
      });
    this.credentials = new CredentialsProvider({
      region: config.region,
      identityPoolId: config.identityPoolId,
      userPoolId: config.userPoolId,
      getIdToken: () => this.getIdToken(),
    });
  }

  async restore(): Promise<AuthUser | null> {
    try {
      const { tokens } = await this.auth.fetchAuthSession();
      return tokens?.idToken ? userFromToken(tokens.idToken) : null;
    } catch {
      return null;
    }
  }

  async signIn(email: string, password: string): Promise<AuthUser> {
    const username = normalize(email);
    let result;
    try {
      result = await this.signInOnce(username, password);
    } catch (error) {
      throw toAuthError(error);
    }

    if (!result.isSignedIn) {
      // Cuenta sin verificar: se lleva a la persona a introducir el código.
      throw new AuthError(result.nextStep.signInStep === "CONFIRM_SIGN_UP" ? "not_confirmed" : "unsupported");
    }
    const { tokens } = await this.auth.fetchAuthSession();
    if (!tokens?.idToken) {
      throw new AuthError("unknown");
    }
    return userFromToken(tokens.idToken);
  }

  async signUp(email: string, password: string): Promise<void> {
    const username = normalize(email);
    try {
      await this.auth.signUp({ username, password, options: { userAttributes: { email: username } } });
    } catch (error) {
      throw toAuthError(error);
    }
  }

  async confirmSignUp(email: string, code: string): Promise<void> {
    try {
      await this.auth.confirmSignUp({ username: normalize(email), confirmationCode: code.trim() });
    } catch (error) {
      throw toAuthError(error);
    }
  }

  async resendCode(email: string): Promise<void> {
    try {
      await this.auth.resendSignUpCode({ username: normalize(email) });
    } catch (error) {
      throw toAuthError(error);
    }
  }

  signOut(): void {
    this.credentials.clear();
    // Borra la sesión local de inmediato; la revocación del refresh token es de mejor esfuerzo.
    void this.auth.signOut().catch(() => undefined);
  }

  get(force = false): Promise<AwsCredentials> {
    return this.credentials.get(force);
  }

  /** Si quedó una sesión guardada de antes, se cierra y se vuelve a intentar una sola vez. */
  private async signInOnce(username: string, password: string) {
    try {
      return await this.auth.signIn({ username, password });
    } catch (error) {
      if (error instanceof UserAlreadyAuthenticatedException) {
        await this.auth.signOut();
        return this.auth.signIn({ username, password });
      }
      throw error;
    }
  }

  private async getIdToken(): Promise<string> {
    // fetchAuthSession renueva los tokens con el refresh token cuando están por caducar.
    const { tokens } = await this.auth.fetchAuthSession();
    if (!tokens?.idToken) {
      throw new AuthError("invalid_credentials");
    }
    return tokens.idToken.toString();
  }
}
