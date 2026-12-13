"""Genera frontend/.env.local con los valores del stack desplegado.

Uso:
    .venv/bin/python scripts/write_frontend_env.py [--stack interview-copilot] [--region us-east-2]
                                                   [--output frontend/.env.local]

Solo escribe identificadores públicos (URL de la API, IDs de Cognito y región). No contiene
contraseñas ni claves. El archivo no se versiona (.gitignore ya ignora *.local).
"""
import argparse
from pathlib import Path

import boto3

# Salida del stack -> variable de entorno de Vite.
MAPPING = {
    "ApiUrl": "VITE_API_URL",
    "AwsRegion": "VITE_AWS_REGION",
    "UserPoolId": "VITE_USER_POOL_ID",
    "UserPoolClientId": "VITE_USER_POOL_CLIENT_ID",
    "IdentityPoolId": "VITE_IDENTITY_POOL_ID",
}


def read_outputs(stack: str, region: str) -> dict[str, str]:
    """Salidas del stack de CloudFormation como diccionario."""
    cfn = boto3.client("cloudformation", region_name=region)
    items = cfn.describe_stacks(StackName=stack)["Stacks"][0].get("Outputs", [])
    return {o["OutputKey"]: o["OutputValue"] for o in items}


def env_lines(outputs: dict[str, str], stack: str) -> list[str]:
    """Líneas del archivo .env. Falla si falta alguna salida necesaria."""
    missing = [key for key in MAPPING if key not in outputs]
    if missing:
        raise SystemExit(f"Al stack '{stack}' le faltan las salidas: {', '.join(missing)}")
    return [
        f"# Generado por scripts/write_frontend_env.py desde el stack '{stack}'. No se versiona.",
        *(f"{env_name}={outputs[key]}" for key, env_name in MAPPING.items()),
    ]


def write_env(outputs: dict[str, str], stack: str, output: Path) -> None:
    output.write_text("\n".join(env_lines(outputs, stack)) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stack", default="interview-copilot")
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--output", default=str(Path(__file__).resolve().parents[1] / "frontend" / ".env.local"))
    args = parser.parse_args()

    write_env(read_outputs(args.stack, args.region), args.stack, Path(args.output))
    print(f"Escrito {args.output} con {len(MAPPING)} variables.")


if __name__ == "__main__":
    main()
