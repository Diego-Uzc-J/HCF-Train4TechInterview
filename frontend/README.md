# Frontend - Copiloto de Entrevistas Técnicas

React + Vite + TypeScript. Habla con la API desplegada firmando cada petición con SigV4 usando
credenciales temporales de Cognito (User Pool para el inicio de sesión, Identity Pool para las credenciales).

## Requisitos

- Node 20.19 o superior (o 22.12 o superior) y npm.
- El backend desplegado (`sam deploy`), porque el frontend usa su URL y sus IDs de Cognito.

## Puesta en marcha

```bash
cd frontend
npm install
../.venv/bin/python ../scripts/write_frontend_env.py   # genera .env.local con las salidas del stack
npm run dev                                            # http://localhost:5173
```

El puerto 5173 es fijo (`strictPort`). Por defecto el backend solo acepta por CORS el dominio de
CloudFront, así que para desarrollar en local hay que permitir `localhost` (un solo origen a la vez):
`scripts/deploy.sh http://localhost:5173`. Para volver al dominio de CloudFront: `scripts/deploy.sh`.

## Despliegue en CloudFront
```bash
scripts/deploy.sh   # sam build + sam deploy + compilar y subir a S3 + invalidar + smoke test
```
Solo el frontend (sin tocar el backend): `.venv/bin/python scripts/deploy_frontend.py`.
Smoke test aislado: `.venv/bin/python scripts/smoke_test.py`. La URL es la salida `FrontendUrl` del stack.
E2E contra la URL pública (crea antes el usuario de prueba y exporta `E2E_EMAIL` y `E2E_PASSWORD`):
`E2E_BASE_URL=<FrontendUrl> npm run e2e`.

Para entrar hace falta una cuenta. Se puede crear desde la propia pantalla («Crear una cuenta»,
con verificación por correo) o por administrador:

```bash
POOL=<UserPoolId>
aws cognito-idp admin-create-user --user-pool-id $POOL --username tu@correo.com \
  --message-action SUPPRESS --user-attributes Name=email,Value=tu@correo.com Name=email_verified,Value=true
aws cognito-idp admin-set-user-password --user-pool-id $POOL --username tu@correo.com \
  --password '<contraseña>' --permanent
```

## Scripts

| Comando | Qué hace |
|---|---|
| `npm run dev` | Servidor de desarrollo. |
| `npm run build` | Comprueba tipos y genera `dist/`. |
| `npm test` | Pruebas unitarias y de componentes (Vitest, jsdom). |
| `npm run typecheck` | Solo comprobación de tipos. |
| `npm run e2e` | Recorrido completo en Chrome real contra el backend desplegado (ver abajo). |

## Prueba de extremo a extremo

`e2e/e2e.mjs` abre Chrome headless (`puppeteer-core`, sin descargar navegador), levanta `vite` y recorre:
inicio de sesión (SRP real), entrevista de 1 y de 5 preguntas, reanudar desde el historial, guardrail,
bloqueo temporal y cierre de sesión. Usa el backend real, así que consume cupo de Bedrock
(unas 25 llamadas al modelo) y deja al usuario de prueba bloqueado una hora.

```bash
E2E_EMAIL=e2e@example.com E2E_PASSWORD='<contraseña>' npm run e2e
```

Variables opcionales: `E2E_BASE_URL`, `E2E_CHROME` (por defecto `/usr/bin/google-chrome`),
`E2E_SHOTS` (capturas, por defecto `/tmp/e2e-shots`) y `E2E_SKIP_BLOCK=1`.

## Estructura

```
src/
  config.ts            variables VITE_* validadas
  api/                 cliente firmado (client.ts), errores (errors.ts), contrato (types.ts)
  auth/                Cognito (cognito.ts), credenciales del Identity Pool (credentials.ts), errores en español
  restriction/         bloqueo y límites de uso con cuenta atrás
  components/          formulario, conversación, respuesta, evaluación, avisos
  pages/               inicio de sesión, inicio (nueva entrevista e historial), entrevista
  lib/labels.ts        etiquetas en español y formatos
  contract.test.ts     comprueba que los enums coinciden con los del backend (lee backend/app/models/enums.py)
```

## Decisiones

- **Credenciales AWS solo en memoria**: se renuevan 5 minutos antes de caducar. Los tokens de Cognito los guarda la
  biblioteca en `localStorage` para que la sesión sobreviva a recargar la página.
- **Sin reintentos automáticos** salvo uno cuando API Gateway rechaza la firma (credenciales caducadas): un 429, un
  502 o un 400 consumen cupo o pueden tener efectos, y decide la persona usuaria. `aws4fetch` reintenta hasta 10
  veces por defecto, por eso se usa solo para firmar (`sign`) y no para enviar.
- **Todo el texto del modelo y del usuario se muestra como texto plano** (React lo escapa; no hay `dangerouslySetInnerHTML`).
