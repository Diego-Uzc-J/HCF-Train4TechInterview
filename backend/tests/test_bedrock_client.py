import boto3
import pytest
from botocore.stub import Stubber

from app.services.bedrock_client import BedrockClient, BedrockError

MODEL = "us.amazon.nova-lite-v1:0"


def make_client():
    raw = boto3.client("bedrock-runtime", region_name="us-east-2")
    return BedrockClient(raw, MODEL), Stubber(raw)


def converse_response(text="¿Qué es un índice?", blocks=None):
    content = blocks if blocks is not None else [{"text": text}]
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 50, "outputTokens": 12, "totalTokens": 62},
        "metrics": {"latencyMs": 400},
    }


def test_generate_envia_system_y_user_y_parsea_la_respuesta():
    client, stub = make_client()
    expected = {
        "modelId": MODEL,
        "system": [{"text": "SISTEMA"}],
        "messages": [{"role": "user", "content": [{"text": "USUARIO"}]}],
        "inferenceConfig": {"maxTokens": 400, "temperature": 0.7, "topP": 0.9},
    }
    stub.add_response("converse", converse_response("  ¿Qué es un índice?  "), expected)
    with stub:
        result = client.generate("SISTEMA", "USUARIO")

    assert result.text == "¿Qué es un índice?"
    assert result.model_id == MODEL
    assert result.input_tokens == 50
    assert result.output_tokens == 12
    assert result.latency_ms >= 0
    assert result.stop_reason == "end_turn"


def test_generate_une_varios_bloques_de_texto():
    client, stub = make_client()
    stub.add_response("converse", converse_response(blocks=[{"text": "Parte 1. "}, {"text": "Parte 2."}]))
    with stub:
        assert client.generate("s", "u").text == "Parte 1. Parte 2."


def test_error_de_bedrock_se_convierte_en_bedrock_error():
    client, stub = make_client()
    stub.add_client_error("converse", service_error_code="ThrottlingException")
    with stub, pytest.raises(BedrockError):
        client.generate("s", "u")


def test_respuesta_vacia_es_error():
    client, stub = make_client()
    stub.add_response("converse", converse_response(text="   "))
    with stub, pytest.raises(BedrockError):
        client.generate("s", "u")


def test_respuesta_sin_texto_es_error():
    client, stub = make_client()
    stub.add_response("converse", converse_response(blocks=[]))
    with stub, pytest.raises(BedrockError):
        client.generate("s", "u")


def test_el_cliente_de_evaluacion_tiene_mas_tiempo_y_no_reintenta():
    from app.services.bedrock_client import get_bedrock_client, get_evaluation_client

    normal = get_bedrock_client()._client.meta.config
    evaluation = get_evaluation_client()._client.meta.config

    assert normal.read_timeout == 12
    assert evaluation.read_timeout == 15
    # Intentos totales, contando el primero (botocore).
    assert normal.retries["total_max_attempts"] == 2
    assert evaluation.retries["total_max_attempts"] == 1
    assert get_evaluation_client().model_id == get_bedrock_client().model_id
