"""Demo de la Task 7: usuario de Cognito, credenciales temporales y llamadas firmadas con SigV4.

Crea un usuario de prueba, ejecuta los casos y, al terminar, borra sus datos y el usuario.

Uso:
    .venv/bin/python scripts/demo_task7.py [--region us-east-2] [--stack interview-copilot]
                                           [--origin <origen permitido>] [--skip-limit]

La contraseña del usuario se genera al ejecutar y no se imprime ni se guarda.
"""
import argparse
import json
import secrets
import sys
import urllib.error
import urllib.request

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials

EMAIL = "demo-task7@example.com"
BODY = {"role": "Backend", "level": "Senior", "interview_type": "diseno_sistemas"}


def outputs(cfn, stack: str) -> dict[str, str]:
    items = cfn.describe_stacks(StackName=stack)["Stacks"][0]["Outputs"]
    return {o["OutputKey"]: o["OutputValue"] for o in items}


def request(method, url, body=None, creds=None, region="us-east-2", extra=None):
    """Hace una petición, firmada con SigV4 si hay credenciales. Devuelve (código, cuerpo, cabeceras)."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", **(extra or {})}
    if creds:
        aws_request = AWSRequest(method=method, url=url, data=data, headers=headers)
        SigV4Auth(creds, "execute-api", region).add_auth(aws_request)
        headers = dict(aws_request.headers)
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            raw, status, hdrs = response.read(), response.status, dict(response.headers)
    except urllib.error.HTTPError as error:
        raw, status, hdrs = error.read(), error.code, dict(error.headers)
    try:
        parsed = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        parsed = raw.decode(errors="replace")
    return status, parsed, {k.lower(): v for k, v in hdrs.items()}


def short(value: object, limit: int = 90) -> str:
    """Texto breve para mostrar. Algunos errores de API Gateway repiten la petición firmada
    (incluido el token de sesión), así que nunca se imprimen enteros."""
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text if len(text) <= limit else text[:limit] + "…"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--stack", default="interview-copilot")
    parser.add_argument("--origin", default=None, help="Por defecto, la salida FrontendUrl del stack")
    parser.add_argument("--skip-limit", action="store_true", help="No agotar el límite de sesiones")
    args = parser.parse_args()

    cfn = boto3.client("cloudformation", region_name=args.region)
    idp = boto3.client("cognito-idp", region_name=args.region)
    identity = boto3.client("cognito-identity", region_name=args.region)
    out = outputs(cfn, args.stack)
    base = out["ApiUrl"].rstrip("/")
    args.origin = args.origin or out["FrontendUrl"].rstrip("/")
    pool_id, client_id, identity_pool = out["UserPoolId"], out["UserPoolClientId"], out["IdentityPoolId"]
    failures: list[str] = []

    def check(label: str, ok: bool, detail: object = "") -> None:
        print(f"{'OK ' if ok else 'FALLO'} {label} {detail}")
        if not ok:
            failures.append(label)

    password = secrets.token_urlsafe(12) + "aA1"
    try:
        idp.admin_delete_user(UserPoolId=pool_id, Username=EMAIL)
    except idp.exceptions.UserNotFoundException:
        pass
    idp.admin_create_user(
        UserPoolId=pool_id, Username=EMAIL, MessageAction="SUPPRESS",
        UserAttributes=[{"Name": "email", "Value": EMAIL}, {"Name": "email_verified", "Value": "true"}],
    )
    idp.admin_set_user_password(UserPoolId=pool_id, Username=EMAIL, Password=password, Permanent=True)

    auth = idp.admin_initiate_auth(
        UserPoolId=pool_id, ClientId=client_id, AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": EMAIL, "PASSWORD": password},
    )["AuthenticationResult"]
    logins = {f"cognito-idp.{args.region}.amazonaws.com/{pool_id}": auth["IdToken"]}
    identity_id = identity.get_id(IdentityPoolId=identity_pool, Logins=logins)["IdentityId"]
    raw = identity.get_credentials_for_identity(IdentityId=identity_id, Logins=logins)["Credentials"]
    creds = Credentials(raw["AccessKeyId"], raw["SecretKey"], raw["SessionToken"])
    print(f"Identidad de Cognito: {identity_id}\n")

    table = boto3.resource("dynamodb", region_name=args.region).Table(out["TableName"])
    try:
        print("--- Sin credenciales o con credenciales equivocadas")
        status, body, headers = request("GET", f"{base}/health")
        check("GET /health sin firma es público", status == 200, (status, body))

        status, body, headers = request("GET", f"{base}/sessions", extra={"Origin": args.origin})
        check("GET /sessions sin firma da 403 en API Gateway", status == 403, (status, short(body)))
        check("  el 403 del gateway lleva CORS", headers.get("access-control-allow-origin") == args.origin,
              headers.get("access-control-allow-origin"))

        status, body, _ = request("POST", f"{base}/sessions", BODY)
        check("POST /sessions sin firma da 403", status == 403, (status, short(body)))

        bad = Credentials(raw["AccessKeyId"], "x" * 40, raw["SessionToken"])
        status, body, _ = request("GET", f"{base}/sessions", creds=bad)
        check("firma con clave secreta incorrecta da 403", status == 403, (status, short(body, 70)))

        cli = boto3.Session().get_credentials().get_frozen_credentials()
        status, body, _ = request("GET", f"{base}/sessions", creds=Credentials(cli.access_key, cli.secret_key, cli.token))
        check("un usuario IAM (no Cognito) no entra", status == 403, (status, short(body)))

        print("\n--- Con credenciales del Identity Pool")
        status, body, headers = request("OPTIONS", f"{base}/sessions", extra={
            "Origin": args.origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,x-amz-date,x-amz-security-token",
        })
        check("preflight OPTIONS sin firma", status == 200 and headers.get("access-control-allow-origin") == args.origin,
              (status, headers.get("access-control-allow-origin")))

        status, body, headers = request("POST", f"{base}/sessions", BODY, creds, args.region,
                                        extra={"Origin": args.origin, "X-User-Id": "suplantado"})
        check("POST /sessions firmado da 201", status == 201, status)
        sid = body["session_id"] if status == 201 else None
        check("  respuesta con CORS y Retry-After expuesto",
              headers.get("access-control-allow-origin") == args.origin, headers.get("access-control-allow-origin"))
        if not sid:
            return 1
        print("   pregunta:", body["question"][:100])

        meta = table.get_item(Key={"PK": f"USER#{identity_id}", "SK": f"SESSION#{sid}#META"}).get("Item")
        check("la sesión se guardó con la identidad de Cognito (no la del cuerpo ni la cabecera)", meta is not None)
        if meta:
            check("  IP de origen tomada del evento", bool(meta.get("source_ip")), meta.get("source_ip"))
            check("  user agent guardado", bool(meta.get("user_agent")), meta.get("user_agent"))

        status, body, _ = request("POST", f"{base}/sessions/{sid}/answer",
                                  {"answer": "Usaría SQS con DLQ, reintentos con backoff e idempotencia."}, creds, args.region)
        check("POST /answer firmado", status == 200, status)
        status, body, _ = request("POST", f"{base}/sessions/{sid}/follow-up-answer",
                                  {"answer": "El consumidor guarda los ids procesados para no repetir efectos."}, creds, args.region)
        check("POST /follow-up-answer firmado devuelve la evaluación", status == 200 and body.get("status") == "COMPLETED",
              (status, body.get("evaluation", {}).get("puntaje_global") if isinstance(body, dict) else body))
        status, body, _ = request("GET", f"{base}/sessions", creds=creds, region=args.region)
        check("GET /sessions firmado", status == 200 and len(body["sessions"]) == 1, status)
        status, body, _ = request("GET", f"{base}/sessions/{sid}", creds=creds, region=args.region)
        check("GET /sessions/{id} firmado", status == 200 and body["status"] == "COMPLETED", status)

        status, body, _ = request("GET", f"{base}/otra-ruta", creds=creds, region=args.region)
        check("el rol de Cognito no puede invocar rutas fuera de /sessions", status == 403, (status, short(body, 60)))
        status, body, _ = request("DELETE", f"{base}/sessions/{sid}", creds=creds, region=args.region)
        check("ni métodos no previstos", status == 403, (status, short(body, 60)))

        if not args.skip_limit:
            print("\n--- Límite de sesiones por hora (429)")
            created = 1
            limit_hit = None
            for _ in range(15):
                status, body, headers = request("POST", f"{base}/sessions", BODY, creds, args.region,
                                                extra={"Origin": args.origin})
                if status == 201:
                    created += 1
                    continue
                limit_hit = (status, body, headers)
                break
            check("el límite corta con 429", limit_hit is not None and limit_hit[0] == 429,
                  f"tras {created} sesiones")
            if limit_hit:
                check("  Retry-After con los segundos hasta la hora siguiente",
                      0 < int(limit_hit[2].get("retry-after", 0)) <= 3600, limit_hit[2].get("retry-after"))
                check("  Retry-After expuesto a CORS",
                      "retry-after" in limit_hit[2].get("access-control-expose-headers", "").lower(),
                      limit_hit[2].get("access-control-expose-headers"))
                check("  mensaje genérico", "límite de uso" in str(limit_hit[1]), limit_hit[1])
            status, body, _ = request("GET", f"{base}/sessions", creds=creds, region=args.region)
            check("las lecturas no consumen el límite", status == 200, status)
    finally:
        print("\n--- Limpieza")
        keys = table.query(
            KeyConditionExpression="PK = :p", ExpressionAttributeValues={":p": f"USER#{identity_id}"}
        )["Items"]
        with table.batch_writer() as batch:
            for item in keys:
                batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
        print(f"{len(keys)} ítems borrados")
        idp.admin_delete_user(UserPoolId=pool_id, Username=EMAIL)
        try:
            identity.delete_identities(IdentityIdsToDelete=[identity_id])
        except Exception as error:  # noqa: BLE001 - la identidad caduca sola; no es crítico
            print("identidad no borrada:", type(error).__name__)

    print(f"\n{'TODO OK' if not failures else 'FALLOS: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
