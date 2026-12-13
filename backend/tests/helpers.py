"""Utilidades compartidas por las pruebas de la API."""
import json

from app.services.bedrock_client import ModelResponse

QUESTION = "¿Cómo diseñarías un sistema de colas con reintentos?"
FOLLOW_UP = "¿Qué pasa si el consumidor falla a mitad del procesamiento?"


class FakeLLM:
    """Sustituto de BedrockClient. `on_call` permite simular efectos durante la llamada."""

    def __init__(self, text=QUESTION, error=None, on_call=None, texts=None):
        self.text = text
        self.texts = list(texts) if texts else None  # respuestas sucesivas, la última se repite
        self.error = error
        self.on_call = on_call
        self.calls = []

    def generate(self, system, user, **kwargs):
        self.calls.append((system, user))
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
            latency_ms=700,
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
