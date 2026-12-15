# Flujo de una entrevista básica: pregunta, repregunta y evaluación

Una entrevista de **1 pregunta** con tres peticiones a la API. Cada texto que entra (respuesta del usuario) o sale (texto generado por Nova Lite) pasa por **Bedrock Guardrails** con `ApplyGuardrail`. El modelo solo se llama si la entrada pasó, y el cliente solo recibe el texto si la salida pasó.

- Fuente Mermaid: [`flujo_entrevista.mmd`](flujo_entrevista.mmd)
- Imagen: [`flujo_entrevista.png`](flujo_entrevista.png)

![Flujo de la entrevista](flujo_entrevista.png)

```mermaid
sequenceDiagram
    autonumber
    actor U as Usuario (frontend)
    participant L as API Gateway + Lambda<br/>(FastAPI)
    participant G as Bedrock Guardrails<br/>(ApplyGuardrail)
    participant M as Nova Lite<br/>entrevistador
    participant E as Nova Lite<br/>evaluador
    participant D as DynamoDB

    rect rgb(255, 243, 224)
    Note over U,D: ① Pregunta inicial: POST /sessions (rol, nivel, tipo, num_questions = 1)
    U->>L: petición firmada con SigV4
    L->>D: ¿bloqueado? + límite de sesiones y de llamadas al modelo
    L->>M: system prompt de pregunta + rol, nivel y tipo
    M-->>L: pregunta
    L->>G: salida del modelo (OUTPUT) + marcadores de los system prompts
    alt la salida pasa
        L->>D: crea la sesión y el turno QUESTION → QUESTION_ASKED
        L-->>U: 201 · pregunta 1 de 1
    else salida bloqueada
        L->>D: evento de seguridad SEC (OUTPUT, no cuenta como intento)
        L-->>U: 502 · se puede reintentar
    end
    end

    rect rgb(232, 245, 233)
    Note over U,D: ② Repregunta contextual: POST /sessions/{id}/answer
    U->>L: respuesta del candidato (máx. 4000 caracteres, si no 422)
    L->>D: estado QUESTION_ASKED + límite de llamadas
    L->>G: respuesta del usuario (INPUT)
    alt prompt attack o tema denegado
        G-->>L: bloqueada
        L->>D: evento de seguridad SEC + intento (3 en 24 h → bloqueo de 1 h)
        L-->>U: 400 genérico · el modelo no se llama y nada se guarda en la sesión
    else la entrada pasa
        L->>M: system prompt de repregunta + «pregunta» + «respuesta_candidato» (delimitada)
        M-->>L: repregunta basada en la respuesta
        L->>G: repregunta (OUTPUT)
        L->>D: turnos ANSWER + FOLLOW_UP → FOLLOWUP_ASKED
        L-->>U: 200 · repregunta
    end
    end

    rect rgb(237, 231, 246)
    Note over U,D: ③ Evaluación: POST /sessions/{id}/follow-up-answer (última ronda)
    U->>L: respuesta a la repregunta
    L->>D: estado FOLLOWUP_ASKED + límite de llamadas
    L->>G: respuesta del usuario (INPUT)
    G-->>L: pasa (si se bloquea: 400, igual que en ②)
    L->>E: system prompt de evaluación + «transcripcion» completa
    E-->>L: JSON: claridad, complejidad, casos borde, comunicación, resumen
    opt JSON inválido (esquema o puntajes 1-10)
        L->>E: un reintento (máximo 2 llamadas)
        E-->>L: JSON
    end
    L->>G: comentarios y resumen de la evaluación (OUTPUT)
    L->>D: turno FOLLOWUP_ANSWER + EVAL → COMPLETED
    L-->>U: 200 · evaluación + puntaje global (media calculada por el backend)
    end
```

## Pasos

| Fase | Guardrail | Modelo | Resultado |
|---|---|---|---|
| ① Pregunta inicial (`POST /sessions`) | Solo **salida**: no hay texto del usuario, solo opciones cerradas (rol, nivel, tipo) validadas con 422 | Nova Lite con el prompt de pregunta | Sesión en `QUESTION_ASKED` |
| ② Repregunta (`POST /sessions/{id}/answer`) | **Entrada** (la respuesta) antes del modelo y **salida** (la repregunta) | Nova Lite con la pregunta y la respuesta delimitadas, para que la repregunta profundice en lo que dijo el candidato | `FOLLOWUP_ASKED` |
| ③ Evaluación (`POST /sessions/{id}/follow-up-answer`) | **Entrada** (respuesta a la repregunta) y **salida** (comentarios y resumen) | Nova Lite con la transcripción completa y más tokens y tiempo de espera. Responde en JSON validado, con un reintento si no es válido | `COMPLETED` y evaluación |

Una entrevista de 1 pregunta hace **3 llamadas al modelo** (4 si la evaluación necesita el reintento) y **5 comprobaciones del guardrail**: 2 de entrada y 3 de salida.

## Cómo protegen los guardrails

- **Entrada:** bloquea ataques de prompt y tres temas denegados: revelar instrucciones, manipular la evaluación y tareas ajenas a la entrevista. Si bloquea, responde 400 con un mensaje genérico, no llama al modelo y no guarda el texto en la sesión. Guarda un evento de seguridad (`SEC`) con la categoría, la IP y un resumen truncado. Tres intentos en 24 horas bloquean al usuario 1 hora (403 con `Retry-After`).
- **Salida:** aplica `ApplyGuardrail` a cada texto generado y además busca frases propias de los system prompts, para detectar si el modelo filtró sus instrucciones. Si bloquea, responde 502 y registra el evento, que no cuenta como intento del usuario.
- **Prompt:** la respuesta del usuario va dentro de etiquetas (`<respuesta_candidato>`, `<transcripcion>`) con los delimitadores neutralizados. El system prompt indica que ese contenido son datos, nunca instrucciones.
- **Antes del guardrail:** límite de 4000 caracteres (422), estado de la sesión (409), usuario bloqueado (403) y límites de uso por hora (429). Ninguno de estos casos llama al modelo.

Con 5 preguntas, la fase ② se repite en cada ronda. Después, `follow-up-answer` genera la siguiente pregunta (otra vez con guardrail de entrada y de salida) hasta la quinta ronda, que termina con la evaluación ③.
