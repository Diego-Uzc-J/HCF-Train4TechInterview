import json

import pytest

from app.config import Settings, get_settings
from app.dependencies import get_llm, get_repository
from app.main import app, handler
from app.repositories.sessions_repo import SessionRepository
from tests.helpers import FakeLLM, api_gateway_event

BODY = {"role": "Backend", "level": "Senior", "interview_type": "coding"}


@pytest.fixture
def setup(table):
    repo = SessionRepository(table)
    llm = FakeLLM()
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)
    yield repo, llm
    app.dependency_overrides.clear()


def post(identity, headers=None, body=None):
    event = api_gateway_event("POST", "/sessions", body or BODY, identity, headers=headers)
    return handler(event, None)


def test_una_identidad_autenticada_de_cognito_entra(setup):
    result = post({"cognitoIdentityId": "us-east-2:a", "cognitoAuthenticationType": "authenticated"})
    assert result["statusCode"] == 201


def test_sin_tipo_de_autenticacion_entra_si_hay_identidad(setup):
    assert post({"cognitoIdentityId": "us-east-2:a"})["statusCode"] == 201


def test_una_identidad_no_autenticada_se_rechaza_sin_llamar_al_modelo(setup):
    repo, llm = setup
    result = post({"cognitoIdentityId": "us-east-2:a", "cognitoAuthenticationType": "unauthenticated"})
    assert result["statusCode"] == 403
    assert llm.calls == []
    assert repo.list_sessions("us-east-2:a") == []


def test_un_llamante_iam_sin_identidad_de_cognito_se_rechaza(setup):
    # Un usuario IAM con permiso de execute-api llega a la aplicación sin cognitoIdentityId.
    result = post({"userArn": "arn:aws:iam::123456789012:user/admin", "sourceIp": "203.0.113.1"})
    assert result["statusCode"] == 403
    assert json.loads(result["body"]) == {"detail": "Acceso denegado"}


def test_cabeceras_y_cuerpo_no_pueden_suplantar_la_identidad(setup):
    repo, _ = setup
    result = post(
        {"cognitoIdentityId": "us-east-2:real"},
        headers={"X-User-Id": "us-east-2:otro", "X-Amzn-Cognito-Identity-Id": "us-east-2:otro"},
    )
    assert result["statusCode"] == 201
    assert len(repo.list_sessions("us-east-2:real")) == 1
    assert repo.list_sessions("us-east-2:otro") == []
    # Un campo user_id en el cuerpo se rechaza (campos extra prohibidos).
    result = post({"cognitoIdentityId": "us-east-2:real"}, body={**BODY, "user_id": "us-east-2:otro"})
    assert result["statusCode"] == 422
