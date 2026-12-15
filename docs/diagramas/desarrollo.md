# Proceso de desarrollo con Kiro (Spec-Driven Development)

El MVP se construyó con **Kiro** siguiendo **Spec-Driven Development (SDD)**: primero se acordó qué construir y cómo, en tres documentos de especificación, y después se implementó tarea por tarea, verificando cada una contra AWS real antes de pasar a la siguiente.

- Fuente Mermaid: [`desarrollo.mmd`](desarrollo.mmd)
- Imagen: [`desarrollo.png`](desarrollo.png)

![Proceso de desarrollo](desarrollo.png)

```mermaid
flowchart TB
    idea(["💡 Idea: copiloto de entrevistas técnicas con Bedrock, Lambda, DynamoDB y guardrails"])

    subgraph sdd["① Kiro · Spec-Driven Development (SDD): la especificación antes que el código"]
        direction LR
        q["Preguntas de<br/>aclaración<br/>auth · modelo · stack<br/>guardrails · privacidad"]
        req["requirements.md<br/>historias + criterios EARS<br/>WHEN … THE SYSTEM SHALL …<br/>RF · RS · RP · RN"]
        des["design.md<br/>arquitectura · API<br/>modelo de datos · prompts<br/>guardrails · riesgos"]
        tasks["tasks.md<br/>Tasks 1 a 10 + 4.1<br/>guía · tests · demo<br/>requisitos que cubre"]
        q --> req --> des --> tasks
    end

    subgraph loop["② Ciclo por tarea, repetido de la Task 1 a la Task 10"]
        direction LR
        impl["Implementar<br/>backend · template.yaml<br/>frontend · scripts"]
        test["Probar<br/>pytest + moto · Vitest<br/>E2E en Chrome<br/>suite adversarial"]
        dep["Desplegar<br/>sam build / deploy<br/>scripts/deploy.sh"]
        ver["Verificar en AWS<br/>Bedrock real · smoke test<br/>CloudWatch · DynamoDB"]
        doc["Documentar<br/>IMPLEMENTATION_LOG<br/>memory.md · design.md<br/>tasks.md marcada"]
        commit["Sugerir commit<br/>git lo ejecuta<br/>el usuario"]
        impl --> test --> dep --> ver --> doc --> commit
        ver -. "hallazgo: se corrige<br/>y se vuelve a probar" .-> impl
    end

    subgraph ctx["Contexto persistente de Kiro (entre sesiones y tareas)"]
        direction LR
        st["Steering<br/>.kiro/steering/implementation-log.md<br/>registro obligatorio al cerrar cada tarea"]
        mem["memory.md<br/>estado · decisiones · pendientes<br/>para la siguiente tarea"]
        chg["Cambio de alcance<br/>«¿y si quiero 5 preguntas?»<br/>→ se actualizan las specs: Task 4.1"]
    end

    mvp(["🚀 MVP en AWS: frontend en CloudFront · 537 tests de backend + 252 de frontend · README y guion de demo"])

    idea --> sdd
    sdd --> loop
    ctx -.-> loop
    loop --> mvp

    classDef kiro fill:#7B42F6,stroke:#3B1F7A,color:#fff
    classDef ctxn fill:#C9B6FF,stroke:#3B1F7A,color:#1A1033
    classDef work fill:#FF9900,stroke:#232F3E,color:#232F3E
    classDef qa fill:#3F8624,stroke:#232F3E,color:#fff
    classDef ends fill:#232F3E,stroke:#FF9900,color:#fff
    class q,req,des,tasks kiro
    class st,mem,chg ctxn
    class impl,dep,commit work
    class test,ver,doc qa
    class idea,mvp ends
    style sdd fill:#F3EDFF,stroke:#7B42F6
    style loop fill:#FFF6E8,stroke:#FF9900
    style ctx fill:#F7F4FF,stroke:#9C83E0,stroke-dasharray: 5 5
```

## Fases

### ① Especificación (SDD)
Antes de escribir código, Kiro hizo preguntas de aclaración (autenticación, modelo e idioma, stack, guardrails y privacidad) y generó tres documentos en `.kiro/specs/interview-copilot/`:

| Documento | Contenido |
|---|---|
| `requirements.md` | Historias de usuario y criterios de aceptación en formato **EARS** (`WHEN … THE SYSTEM SHALL …`), con 78 criterios: funcionales (RF), seguridad y guardrails (RS), persistencia (RP) y no funcionales (RN) |
| `design.md` | Arquitectura, API, máquina de estados, modelo de DynamoDB, prompts, guardrails, autenticación, hosting, observabilidad, pruebas y riesgos |
| `tasks.md` | Plan de 10 tareas incrementales (más la 4.1). Cada una tiene objetivo, guía, tests, demo y los requisitos que cubre |

### ② Ciclo por tarea
Cada tarea siguió el mismo ciclo:
1. **Implementar** backend, plantilla SAM, frontend o scripts, según la tarea.
2. **Probar** con pytest y moto, Vitest, el E2E en Chrome o la suite adversarial.
3. **Desplegar** con `sam build` / `sam deploy`, y desde la Task 9 con `scripts/deploy.sh`.
4. **Verificar en AWS real**: llamadas a Bedrock, smoke test, logs de CloudWatch y datos en DynamoDB.
5. **Documentar**: `docs/IMPLEMENTATION_LOG.md`, `memory.md`, `design.md`, y marcar la tarea en `tasks.md`.
6. **Sugerir el mensaje de commit**. git lo ejecuta el usuario.

Cuando la verificación encontraba un problema, se volvía a implementar. Por ejemplo, el filtro de insultos del guardrail bloqueaba un 33 % de las evaluaciones legítimas y se bajó a LOW en la Task 8.

### Contexto persistente
- **Steering** (`.kiro/steering/implementation-log.md`): regla del workspace que obliga a registrar cada tarea al cerrarla, con objetivo, archivos, decisiones, contratos y deuda técnica.
- **`memory.md`**: estado, decisiones y pendientes que se pasan de una tarea a la siguiente y de una sesión a otra.
- **Cambio de alcance**: cuando surgió la pregunta «¿y si quiero 5 preguntas?», primero se actualizaron las specs (requisitos, diseño y tareas) y se añadió la **Task 4.1**. Después se implementó.

## Tareas

| Tarea | Resultado |
|---|---|
| 1 | Esqueleto FastAPI en Lambda con SAM |
| 2 | Modelos de dominio y DynamoDB |
| 3 | Pregunta inicial con Bedrock Nova Lite |
| 4 y 4.1 | Respuesta y repregunta; entrevistas de 1 o 5 preguntas |
| 5 | Evaluación estructurada y endpoints de lectura |
| 6 | Bedrock Guardrails contra prompt injection y bloqueo de usuarios |
| 7 | Cognito + IAM, CORS y límites de uso |
| 8 | Frontend React + Vite |
| 9 | Hosting en S3 + CloudFront y despliegue integrado |
| 10 | Observabilidad, suite adversarial, README y guion de demo |

Resultado: el MVP desplegado en AWS, con 537 tests de backend, 252 de frontend, un E2E en Chrome y una suite adversarial contra el stack.
