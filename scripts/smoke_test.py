"""Smoke test del despliegue (Tarea 9). Solo stdlib.

Uso: python scripts/smoke_test.py [--stack interview-copilot] [--region us-east-2]
Sale con código 1 si falla alguna comprobación.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import urllib.error
import urllib.request

EVIL_ORIGIN = "https://evil.example.com"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D401
        return None


def request(url: str, method: str = "GET", headers: dict | None = None):
    """Devuelve (status, headers en minúsculas, body) sin seguir redirecciones."""
    req = urllib.request.Request(url, method=method, headers=headers or {})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=20) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, err.read().decode("utf-8", "replace")


def stack_outputs(stack: str, region: str) -> dict[str, str]:
    import json

    out = subprocess.run(
        ["aws", "cloudformation", "describe-stacks", "--stack-name", stack, "--region", region,
         "--query", "Stacks[0].Outputs", "--output", "json"],
        check=True, capture_output=True, text=True,
    ).stdout
    return {o["OutputKey"]: o["OutputValue"] for o in json.loads(out)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stack", default="interview-copilot")
    parser.add_argument("--region", default="us-east-2")
    args = parser.parse_args()

    outs = stack_outputs(args.stack, args.region)
    site = outs["FrontendUrl"].rstrip("/")
    api = outs["ApiUrl"].rstrip("/")
    bucket = outs["FrontendBucketName"]
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(f"[{'OK' if ok else 'FALLO'}] {name} {detail}")

    status, h, body = request(site + "/")
    check("CloudFront sirve index.html", status == 200 and 'id="root"' in body, f"({status})")
    check("index.html no-cache", "no-cache" in h.get("cache-control", ""), h.get("cache-control", ""))
    check("HSTS", "max-age=" in h.get("strict-transport-security", ""))
    check("nosniff", h.get("x-content-type-options", "").lower() == "nosniff")
    check("X-Frame-Options DENY", h.get("x-frame-options", "").upper() == "DENY")
    csp = h.get("content-security-policy", "")
    check("CSP con frame-ancestors y connect-src", "frame-ancestors 'none'" in csp and "connect-src" in csp)

    status, h, _ = request(site.replace("https://", "http://") + "/")
    check("http redirige a https", status in (301, 302) and h.get("location", "").startswith("https://"), f"({status})")

    status, _, body = request(site + "/interview/abc123")
    check("Fallback SPA en rutas profundas", status == 200 and 'id="root"' in body, f"({status})")

    m = re.search(r'src="(/assets/[^"]+\.js)"', request(site + "/")[2])
    if m:
        status, h, _ = request(site + m.group(1))
        check("JS: text/javascript", status == 200 and "javascript" in h.get("content-type", ""), h.get("content-type", ""))
        check("JS: cache inmutable", "immutable" in h.get("cache-control", ""), h.get("cache-control", ""))
    else:
        check("Se encontró el bundle JS en index.html", False)

    status, _, body = request(api + "/health")
    check("API /health pública", status == 200, f"({status})")
    status, _, _ = request(api + "/sessions")
    check("API /sessions sin firma rechazada", status in (401, 403), f"({status})")

    pre_headers = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    status, h, _ = request(api + "/sessions", "OPTIONS", {"Origin": site, **pre_headers})
    check("Preflight desde CloudFront permitido", h.get("access-control-allow-origin") == site, f"({status})")
    status, h, _ = request(api + "/sessions", "OPTIONS", {"Origin": EVIL_ORIGIN, **pre_headers})
    check("Preflight desde otro origen no permitido", h.get("access-control-allow-origin") != EVIL_ORIGIN, f"({status})")

    s3_url = f"https://{bucket}.s3.{args.region}.amazonaws.com/index.html"
    status, _, _ = request(s3_url)
    check("Bucket S3 no accesible directamente", status in (401, 403), f"({status})")

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} comprobaciones correctas")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
