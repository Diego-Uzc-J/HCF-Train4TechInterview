"""Compila el frontend y lo publica en S3 + CloudFront.

Uso:
    .venv/bin/python scripts/deploy_frontend.py [--stack interview-copilot] [--region us-east-2]
                                                [--skip-build] [--no-wait]

Pasos:
  1. Lee las salidas del stack y genera frontend/.env.local (las variables VITE_* se fijan al compilar).
  2. Compila (`npm ci` si falta node_modules, y `npm run build`).
  3. Sube dist/ al bucket: primero los archivos con hash, al final index.html, para que ningún
     visitante vea un index.html que apunte a archivos aún inexistentes. Borra lo que ya no existe.
  4. Invalida index.html en CloudFront y espera a que termine.
"""
import argparse
import mimetypes
import subprocess
import sys
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parent))
from write_frontend_env import read_outputs, write_env  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"

# index.html cambia en cada despliegue y nunca debe servirse viejo: se revalida siempre.
CACHE_INDEX = "no-cache"
# Los archivos de assets/ llevan un hash del contenido en el nombre, así que nunca cambian.
CACHE_IMMUTABLE = "public, max-age=31536000, immutable"
CACHE_DEFAULT = "public, max-age=3600"

# El tipo MIME de .js depende del sistema operativo; se fija para que el navegador ejecute los módulos.
MIME_OVERRIDES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".map": "application/json",
    ".woff2": "font/woff2",
    ".ico": "image/x-icon",
    ".txt": "text/plain",
}


def content_type(key: str) -> str:
    suffix = Path(key).suffix.lower()
    if suffix in MIME_OVERRIDES:
        return MIME_OVERRIDES[suffix]
    guessed, _ = mimetypes.guess_type(key)
    return guessed or "application/octet-stream"


def cache_control(key: str) -> str:
    if key == "index.html":
        return CACHE_INDEX
    if key.startswith("assets/"):
        return CACHE_IMMUTABLE
    return CACHE_DEFAULT


def upload_plan(dist: Path) -> list[str]:
    """Claves a subir, en orden: index.html siempre el último."""
    if not (dist / "index.html").is_file():
        raise SystemExit(f"No existe {dist / 'index.html'}: ¿falló la compilación?")
    keys = sorted(p.relative_to(dist).as_posix() for p in dist.rglob("*") if p.is_file())
    return [k for k in keys if k != "index.html"] + ["index.html"]


def stale_keys(existing: list[str], planned: list[str]) -> list[str]:
    """Claves del bucket que ya no forman parte de la compilación."""
    keep = set(planned)
    return sorted(k for k in existing if k not in keep)


def build(skip: bool) -> None:
    if skip:
        return
    if not (FRONTEND / "node_modules").is_dir():
        subprocess.run(["npm", "ci"], cwd=FRONTEND, check=True)
    subprocess.run(["npm", "run", "build"], cwd=FRONTEND, check=True)


def publish(s3, bucket: str, dist: Path) -> tuple[int, int]:
    planned = upload_plan(dist)
    for key in planned:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=(dist / key).read_bytes(),
            ContentType=content_type(key),
            CacheControl=cache_control(key),
        )
    existing = [
        item["Key"]
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket)
        for item in page.get("Contents", [])
    ]
    stale = stale_keys(existing, planned)
    for start in range(0, len(stale), 1000):
        s3.delete_objects(
            Bucket=bucket,
            Delete={"Objects": [{"Key": k} for k in stale[start : start + 1000]], "Quiet": True},
        )
    return len(planned), len(stale)


def invalidate(cloudfront, distribution_id: str, caller: str, wait: bool) -> str:
    response = cloudfront.create_invalidation(
        DistributionId=distribution_id,
        InvalidationBatch={
            "Paths": {"Quantity": 2, "Items": ["/index.html", "/"]},
            "CallerReference": caller,
        },
    )
    invalidation_id = response["Invalidation"]["Id"]
    if wait:
        cloudfront.get_waiter("invalidation_completed").wait(
            DistributionId=distribution_id, Id=invalidation_id, WaiterConfig={"Delay": 5, "MaxAttempts": 60}
        )
    return invalidation_id


def main() -> None:
    from datetime import UTC, datetime

    parser = argparse.ArgumentParser()
    parser.add_argument("--stack", default="interview-copilot")
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--skip-build", action="store_true", help="Publica el dist/ ya compilado")
    parser.add_argument("--no-wait", action="store_true", help="No espera a que termine la invalidación")
    args = parser.parse_args()

    outputs = read_outputs(args.stack, args.region)
    for key in ("FrontendBucketName", "FrontendDistributionId", "FrontendUrl"):
        if key not in outputs:
            raise SystemExit(f"Al stack '{args.stack}' le falta la salida {key}. Despliega primero con `sam deploy`.")

    write_env(outputs, args.stack, FRONTEND / ".env.local")
    print("Configuración del frontend escrita en frontend/.env.local")
    build(args.skip_build)

    uploaded, deleted = publish(boto3.client("s3", region_name=args.region), outputs["FrontendBucketName"], DIST)
    print(f"Subidos {uploaded} archivos a s3://{outputs['FrontendBucketName']} ({deleted} obsoletos borrados)")

    caller = datetime.now(UTC).strftime("deploy-%Y%m%d%H%M%S")
    invalidation = invalidate(boto3.client("cloudfront"), outputs["FrontendDistributionId"], caller, not args.no_wait)
    print(f"Invalidación {invalidation} {'completada' if not args.no_wait else 'enviada'}")
    print(f"Frontend publicado: {outputs['FrontendUrl']}")


if __name__ == "__main__":
    main()
