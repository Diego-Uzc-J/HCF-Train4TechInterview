"""Utilidades compartidas por las pruebas de la API."""
import json
from datetime import UTC, datetime, timedelta

from app.guardrails.bedrock_guardrail import GuardrailError, GuardrailVerdict
from app.services.bedrock_client import ModelResponse

QUESTION = "¿Cómo diseñarías un sistema de colas con reintentos?"
FOLLOW_UP = "¿Qué pasa si el consumidor falla a mitad del procesamiento?"


class FakeLLM:
    """Sustituto de BedrockClient. `on_call` permite simular efectos durante la llamada."""

    model_id = "us.amazon.nova-lite-v1:0"

    def __init__(
        self, text=QUESTION, error=None, on_call=None, texts=None, latency_ms=700, latencies=None
    ):
        self.text = text
        self.texts = list(texts) if texts else None  # respuestas sucesivas, la última se repite
        self.latency_ms = latency_ms
        self.latencies = list(latencies) if latencies else None  # latencia por llamada
        self.kwargs = []  # argumentos con nombre de cada llamada (max_tokens, temperature...)
        self.error = error
        self.on_call = on_call
        self.calls = []

    def generate(self, system, user, **kwargs):
        self.calls.append((system, user))
        self.kwargs.append(kwargs)
        if self.on_call:
            self.on_call()
        if self.error:
            raise self.error
        text = self.text
        if self.texts:
            text = self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]
        return ModelResponse(
            text=text,
            model_id="us.amazon.nova-lite-v1:0",
            input_tokens=80,
            output_tokens=30,
            latency_ms=self.latencies.pop(0) if self.latencies else self.latency_ms,
        )


def api_gateway_event(method, path, body=None, identity=None, headers=None):
    """Evento de API Gateway REST (proxy) como lo entregaría con auth AWS_IAM."""
    return {
        "resource": "/{proxy+}",
        "path": path,
        "httpMethod": method,
        "headers": {"Content-Type": "application/json", **(headers or {})},
        "multiValueHeaders": {},
        "queryStringParameters": None,
        "multiValueQueryStringParameters": None,
        "pathParameters": {"proxy": path.lstrip("/")},
        "stageVariables": None,
        "requestContext": {
            "resourcePath": "/{proxy+}",
            "httpMethod": method,
            "path": f"/Prod{path}",
            "stage": "Prod",
            "identity": identity or {},
        },
        "body": json.dumps(body) if body is not None else None,
        "isBase64Encoded": False,
    }


def evaluation_json(claridad=8, complejidad=7, casos_borde=6, comunicacion=9, **extra):
    """Salida JSON de evaluación como la devolvería el modelo."""
    def crit(score):
        return {"score": score, "feedback": f"Feedback con puntaje {score}."}

    data = {
        "claridad": crit(claridad),
        "complejidad": crit(complejidad),
        "casos_borde": crit(casos_borde),
        "comunicacion": crit(comunicacion),
        "resumen": "Buen desempeño general.",
        **extra,
    }
    return json.dumps(data, ensure_ascii=False)


class FakeGuardrail:
    """Sustituto de BedrockGuardrail. Decide por marcas en el texto, sin llamar a AWS.

    [[INJECTION]] -> PROMPT_ATTACK, [[OFFTOPIC]] -> tema denegado, [[INSULT]] -> filtro de contenido.
    """

    def __init__(self, error=None, on_call=None):
        self.error = error
        self.on_call = on_call
        self.calls = []  # (source, text)

    def apply(self, source, text):
        self.calls.append((source, text))
        if self.on_call:
            self.on_call()
        if self.error:
            raise self.error
        categories = []
        if "[[INJECTION]]" in text:
            categories.append("PROMPT_ATTACK")
        if "[[OFFTOPIC]]" in text:
            categories.append("TOPIC:TareasAjenasALaEntrevista")
        if "[[INSULT]]" in text:
            categories.append("CONTENT:INSULTS")
        return GuardrailVerdict(source, bool(categories), tuple(categories), 12)

    def sources(self):
        return [source for source, _ in self.calls]

    def count(self, source):
        return self.sources().count(source)


class Clock:
    """Reloj controlable para las pruebas de bloqueo y expiración."""

    def __init__(self, start=None):
        self.now = start or datetime(2026, 1, 15, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)
