import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.cors import ALLOWED_HEADERS, add_cors, parse_origins

ORIGIN = "http://localhost:5173"


def make_app(origins: str):
    app = FastAPI()
    add_cors(app, origins)

    @app.get("/limite")
    def limite():
        return JSONResponse({"detail": "x"}, status_code=429, headers={"Retry-After": "120"})

    return app


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("", []),
        ("  ", []),
        ("http://a.com", ["http://a.com"]),
        ("http://a.com/", ["http://a.com"]),
        ("http://a.com, https://b.com/ ,", ["http://a.com", "https://b.com"]),
        ("*", []),
        ("http://a.com,*", ["http://a.com"]),
    ],
)
def test_parse_origins(raw, expected):
    assert parse_origins(raw) == expected


def test_sin_origenes_no_se_instala_el_middleware():
    client = TestClient(make_app(""))
    response = client.get("/limite", headers={"Origin": ORIGIN})
    assert "access-control-allow-origin" not in response.headers


def test_una_respuesta_real_de_un_origen_permitido_lleva_cors_y_expone_retry_after():
    client = TestClient(make_app(ORIGIN))
    response = client.get("/limite", headers={"Origin": ORIGIN})

    assert response.status_code == 429
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "Retry-After" in response.headers["access-control-expose-headers"]
    assert response.headers["retry-after"] == "120"


def test_un_origen_no_permitido_no_recibe_cabeceras_cors():
    client = TestClient(make_app(ORIGIN))
    response = client.get("/limite", headers={"Origin": "https://malicioso.example"})
    assert "access-control-allow-origin" not in response.headers


def test_el_preflight_permite_las_cabeceras_de_sigv4():
    client = TestClient(make_app(ORIGIN))
    response = client.options(
        "/limite",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,x-amz-date,x-amz-security-token,content-type",
        },
    )
    assert response.status_code == 200
    allowed = response.headers["access-control-allow-headers"].lower()
    for header in ("authorization", "x-amz-date", "x-amz-security-token", "content-type"):
        assert header in allowed
    assert "POST" in response.headers["access-control-allow-methods"]


def test_las_cabeceras_permitidas_incluyen_las_que_firma_sigv4():
    for header in ("Authorization", "X-Amz-Date", "X-Amz-Security-Token", "X-Amz-Content-Sha256"):
        assert header in ALLOWED_HEADERS


def test_la_aplicacion_real_lee_el_origen_de_cors_allow_origins():
    """Comprueba el cableado config -> main -> middleware en un intérprete limpio."""
    code = (
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "r = TestClient(app).get('/health', headers={'Origin': 'https://app.example.com'})\n"
        "print(r.headers.get('access-control-allow-origin'))\n"
    )
    backend = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=backend, capture_output=True, text=True, timeout=60,
        env={"CORS_ALLOW_ORIGINS": "https://app.example.com/", "PATH": "", "AWS_DEFAULT_REGION": "us-east-2"},
    )
    assert result.stdout.strip() == "https://app.example.com", result.stderr
