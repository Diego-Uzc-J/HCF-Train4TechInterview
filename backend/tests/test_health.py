from fastapi.testclient import TestClient

from app.main import app, handler

client = TestClient(app)


def test_health_devuelve_ok():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ruta_inexistente_devuelve_404():
    assert client.get("/no-existe").status_code == 404


def test_handler_lambda_responde_evento_api_gateway_rest():
    event = {
        "resource": "/{proxy+}",
        "path": "/health",
        "httpMethod": "GET",
        "headers": {"Host": "example.execute-api.us-east-2.amazonaws.com"},
        "multiValueHeaders": {},
        "queryStringParameters": None,
        "multiValueQueryStringParameters": None,
        "pathParameters": {"proxy": "health"},
        "stageVariables": None,
        "requestContext": {
            "resourcePath": "/{proxy+}",
            "httpMethod": "GET",
            "path": "/Prod/health",
            "stage": "Prod",
            "identity": {"sourceIp": "203.0.113.10"},
        },
        "body": None,
        "isBase64Encoded": False,
    }
    result = handler(event, None)
    assert result["statusCode"] == 200
    assert '"status":"ok"' in result["body"].replace(" ", "")
