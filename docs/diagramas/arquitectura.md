# Diagrama de servicios AWS - Copiloto de Entrevistas Técnicas

Arquitectura desplegada tras la Task 10 (cuenta `150689088331`, región `us-east-2`, stack `interview-copilot`).
Los números de las flechas siguen el orden de una petición: cargar la app, iniciar sesión y responder una pregunta.

- Fuente Mermaid: [`arquitectura.mmd`](arquitectura.mmd)
- Imagen: [`arquitectura.png`](arquitectura.png)

![Diagrama de arquitectura](arquitectura.png)

```mermaid
flowchart LR
    user(["👤 Usuario<br/>Navegador · React + Vite"])

    subgraph edge["Entrega del frontend"]
        cf["Amazon CloudFront<br/>HTTPS · OAC · CSP / HSTS<br/>403/404 → index.html"]
        s3f[("Amazon S3<br/>bucket privado<br/>frontend/dist")]
    end

    subgraph auth["Identidad"]
        up["Amazon Cognito<br/>User Pool<br/>registro · login SRP"]
        ip["Amazon Cognito<br/>Identity Pool<br/>sin anónimos"]
        sts["AWS STS<br/>credenciales temporales"]
        iamu["AWS IAM<br/>AuthenticatedRole<br/>solo 5 rutas de /sessions"]
    end

    subgraph api["Backend"]
        apigw["Amazon API Gateway REST<br/>AWS_IAM · CORS · 10 rps"]
        lambda["AWS Lambda<br/>FastAPI + Mangum<br/>Python 3.12"]
        iaml["AWS IAM<br/>ApiFunctionRole<br/>mínimo privilegio"]
    end

    subgraph ai["IA generativa"]
        gr["Amazon Bedrock Guardrails<br/>prompt attack · temas denegados<br/>entrada y salida"]
        nova["Amazon Bedrock<br/>Nova Lite<br/>preguntas · repreguntas · evaluación"]
    end

    subgraph data["Datos"]
        ddb[("Amazon DynamoDB<br/>sesiones · turnos · evaluación<br/>eventos SEC# · bloqueos · límites")]
        kms["AWS KMS<br/>cifrado en reposo"]
    end

    subgraph obs["Observabilidad"]
        logs["CloudWatch Logs<br/>JSON con request_id / session_id<br/>filtros de métricas"]
        alarms["CloudWatch Alarms<br/>5xx · inyección · gasto"]
        sns["Amazon SNS<br/>notificaciones"]
    end

    user -- "1 · HTML/JS" --> cf
    cf -- "OAC SigV4" --> s3f
    user -- "2 · login SRP" --> up
    up -- "ID token" --> ip
    ip --> sts
    sts -. "asume" .-> iamu
    user -- "3 · petición firmada SigV4" --> apigw
    apigw -- "proxy" --> lambda
    lambda -. "permisos" .-> iaml
    lambda -- "4 · ApplyGuardrail" --> gr
    lambda -- "5 · Converse" --> nova
    lambda -- "6 · lectura/escritura" --> ddb
    ddb -.-> kms
    lambda -- "logs" --> logs
    apigw -- "métrica 5XXError" --> alarms
    logs -- "métricas" --> alarms
    alarms --> sns

    classDef aws fill:#FF9900,stroke:#232F3E,color:#232F3E,font-weight:bold
    classDef sec fill:#DD344C,stroke:#232F3E,color:#fff
    classDef store fill:#3F8624,stroke:#232F3E,color:#fff
    classDef ml fill:#01A88D,stroke:#232F3E,color:#fff
    classDef mon fill:#E7157B,stroke:#232F3E,color:#fff
    classDef person fill:#fff,stroke:#232F3E,color:#232F3E
    class cf,apigw,lambda aws
    class up,ip,sts,iamu,iaml,kms sec
    class s3f,ddb store
    class gr,nova ml
    class logs,alarms,sns mon
    class user person
```

## Cómo se usa cada servicio

### Entrega del frontend
| Servicio | Uso en la aplicación |
|---|---|
| **Amazon CloudFront** | Sirve la aplicación React por HTTPS en `https://d1p9p9rtv3hxg0.cloudfront.net`. Redirige HTTP a HTTPS, devuelve `index.html` en los 403/404 (rutas como `/interview/<id>`) y añade CSP, HSTS, `nosniff` y `X-Frame-Options`. |
| **Amazon S3** | Bucket privado con los archivos compilados (`frontend/dist`). Solo esta distribución lo puede leer, mediante OAC. Otro bucket, el de SAM, guarda los artefactos de despliegue. |

### Identidad
| Servicio | Uso en la aplicación |
|---|---|
| **Amazon Cognito User Pool** | Registro con verificación por correo e inicio de sesión SRP (la contraseña no viaja). Emite el ID token. |
| **Amazon Cognito Identity Pool** | Canjea el ID token por credenciales AWS temporales. No admite identidades anónimas. |
| **AWS STS** | Emite esas credenciales temporales para el rol autenticado. |
| **AWS IAM (AuthenticatedRole)** | El usuario solo puede invocar las 5 rutas de `/sessions`. `/health` es público y queda fuera. |

### Backend
| Servicio | Uso en la aplicación |
|---|---|
| **Amazon API Gateway (REST)** | Recibe las peticiones firmadas con SigV4 y rechaza con 403 las que no lo están (`AWS_IAM`). Responde los preflight de CORS solo para el origen de CloudFront y aplica throttling de 10 rps. |
| **AWS Lambda** | Ejecuta FastAPI con Mangum: crea sesiones, procesa respuestas, genera la evaluación, aplica límites de uso y bloqueos. La identidad del usuario sale del evento firmado de API Gateway. |
| **AWS IAM (ApiFunctionRole)** | Mínimo privilegio: 4 acciones de DynamoDB sobre la tabla, `bedrock:InvokeModel` sobre Nova Lite, `bedrock:ApplyGuardrail` sobre el guardrail y permisos de logs. |

### IA generativa
| Servicio | Uso en la aplicación |
|---|---|
| **Amazon Bedrock Guardrails** | `ApplyGuardrail` sobre cada respuesta del usuario (antes de llamar al modelo) y sobre cada texto generado. Bloquea ataques de prompt, tres temas denegados (revelar instrucciones, manipular la evaluación, tareas ajenas) y contenido ofensivo. Tres intentos en 24 h bloquean al usuario 1 hora. |
| **Amazon Bedrock (Nova Lite)** | API Converse para generar la pregunta, la repregunta y la evaluación final en JSON. Una entrevista usa 3 llamadas con 1 pregunta y 11 con 5. |

### Datos
| Servicio | Uso en la aplicación |
|---|---|
| **Amazon DynamoDB** | Tabla única bajo demanda: sesiones, turnos, evaluaciones, eventos de seguridad (`SEC#`), bloqueos (`STATE#BLOCK`) y contadores de uso por hora. Índice `GSI1` para el historial y TTL de 30 días. |
| **AWS KMS** | Clave administrada por AWS que cifra la tabla en reposo. |

### Observabilidad
| Servicio | Uso en la aplicación |
|---|---|
| **Amazon CloudWatch Logs** | Logs JSON de la Lambda con `request_id` y `session_id`, sin texto del usuario. Tres filtros de métricas generan `InjectionAttempts`, `BlockedRequests` y `ModelCalls`. |
| **Amazon CloudWatch Alarms** | Tres alarmas: errores 5xx de API Gateway, picos de intentos de inyección y llamadas al modelo por hora (gasto). |
| **Amazon SNS** | Tema que recibe las alarmas. La suscripción por correo se activa con el parámetro `AlertEmail` (hoy no hay ninguna). |

## Regenerar la imagen

```bash
echo '{"executablePath":"/usr/bin/google-chrome","args":["--no-sandbox"]}' > /tmp/puppeteer.json
PUPPETEER_SKIP_DOWNLOAD=1 npx -y @mermaid-js/mermaid-cli@12.2.0 \
  -i docs/diagramas/arquitectura.mmd -o docs/diagramas/arquitectura.png -p /tmp/puppeteer.json -b white -s 3
```
