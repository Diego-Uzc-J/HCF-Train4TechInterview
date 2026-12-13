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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stack", default="interview-copilot")
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--output", default=str(Path(__file__).resolve().parents[1] / "frontend" / ".env.local"))
    args = parser.parse_args()

    cfn = boto3.client("cloudformation", region_name=args.region)
    outputs = {
        o["OutputKey"]: o["OutputValue"]
        for o in cfn.describe_stacks(StackName=args.stack)["Stacks"][0].get("Outputs", [])
    }
    missing = [key for key in MAPPING if key not in outputs]
    if missing:
        raise SystemExit(f"Al stack '{args.stack}' le faltan las salidas: {', '.join(missing)}")

    lines = [
        f"# Generado por scripts/write_frontend_env.py desde el stack '{args.stack}'. No se versiona.",
        *(f"{env_name}={outputs[key]}" for key, env_name in MAPPING.items()),
    ]
    output = Path(args.output)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Escrito {output} con {len(MAPPING)} variables.")


if __name__ == "__main__":
    main()
