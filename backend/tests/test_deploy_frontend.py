"""Funciones puras del script de publicación del frontend (scripts/deploy_frontend.py)."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "deploy_frontend.py"
spec = importlib.util.spec_from_file_location("deploy_frontend", SCRIPT)
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


@pytest.mark.parametrize(
    "key,expected",
    [
        ("index.html", "text/html"),
        ("assets/index-abc.js", "text/javascript"),
        ("assets/index-abc.css", "text/css"),
        ("favicon.svg", "image/svg+xml"),
        ("archivo.desconocido", "application/octet-stream"),
    ],
)
def test_content_type(key, expected):
    assert deploy.content_type(key) == expected


def test_cache_control_por_tipo_de_archivo():
    assert deploy.cache_control("index.html") == "no-cache"
    assert "immutable" in deploy.cache_control("assets/index-abc.js")
    assert deploy.cache_control("favicon.svg") == deploy.CACHE_DEFAULT


def test_index_html_se_sube_el_ultimo(tmp_path):
    (tmp_path / "assets").mkdir()
    for name in ("index.html", "assets/a.js", "assets/b.css", "favicon.svg"):
        (tmp_path / name).write_text("x")
    plan = deploy.upload_plan(tmp_path)
    assert plan[-1] == "index.html"
    assert sorted(plan) == sorted(["index.html", "assets/a.js", "assets/b.css", "favicon.svg"])


def test_sin_index_html_el_plan_falla(tmp_path):
    with pytest.raises(SystemExit):
        deploy.upload_plan(tmp_path)


def test_claves_obsoletas():
    assert deploy.stale_keys(["index.html", "assets/old.js", "assets/new.js"], ["assets/new.js", "index.html"]) == ["assets/old.js"]
