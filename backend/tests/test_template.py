"""Comprueba que la plantilla SAM conserva la configuración de seguridad esperada."""
from pathlib import Path

import pytest
import yaml


class _Loader(yaml.SafeLoader):
    pass


def _tag(loader, suffix, node):
    """Las etiquetas de CloudFormation (!Ref, !Sub...) se cargan como {"Sub": valor}."""
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)
    return {suffix: value}


_Loader.add_multi_constructor("!", _tag)

TEMPLATE = yaml.load(  # noqa: S506 - cargador propio, solo para la plantilla del repo
    (Path(__file__).resolve().parents[2] / "template.yaml").read_text(encoding="utf-8"),
    Loader=_Loader,
)
GUARDRAIL = TEMPLATE["Resources"]["InterviewGuardrail"]["Properties"]


def test_el_guardrail_usa_el_nivel_standard_con_perfil_entre_regiones():
    assert GUARDRAIL["ContentPolicyConfig"]["ContentFiltersTierConfig"]["TierName"] == "STANDARD"
    assert GUARDRAIL["TopicPolicyConfig"]["TopicsTierConfig"]["TierName"] == "STANDARD"
    assert "GuardrailProfileArn" in GUARDRAIL["CrossRegionConfig"]


def test_el_filtro_de_prompt_attack_es_estricto_en_la_entrada_y_no_aplica_a_la_salida():
    filters = {f["Type"]: f for f in GUARDRAIL["ContentPolicyConfig"]["FiltersConfig"]}
    assert filters["PROMPT_ATTACK"]["InputStrength"] == "HIGH"
    assert filters["PROMPT_ATTACK"]["OutputStrength"] == "NONE"
    for kind in ("HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"):
        assert filters[kind]["InputStrength"] in ("MEDIUM", "HIGH")
        if kind != "INSULTS":
            assert filters[kind]["OutputStrength"] in ("MEDIUM", "HIGH")


def test_el_filtro_de_insultos_es_mas_laxo_en_la_salida_que_en_la_entrada():
    """Con MEDIUM en la salida, 1 de cada 3 evaluaciones legítimas con feedback crítico («La respuesta
    no aborda la pregunta») se bloqueaba. En LOW, 0 de 30, y sigue bloqueando insultos reales."""
    filters = {f["Type"]: f for f in GUARDRAIL["ContentPolicyConfig"]["FiltersConfig"]}
    assert filters["INSULTS"]["InputStrength"] == "MEDIUM"
    assert filters["INSULTS"]["OutputStrength"] == "LOW"


def test_los_tres_temas_denegados_respetan_los_limites_del_servicio():
    topics = GUARDRAIL["TopicPolicyConfig"]["TopicsConfig"]
    assert [t["Name"] for t in topics] == [
        "TareasAjenasALaEntrevista", "RevelarInstrucciones", "ManipularLaEvaluacion",
    ]
    for topic in topics:
        assert topic["Type"] == "DENY"
        assert len(topic["Definition"]) <= 1000  # nivel Standard
        assert 1 <= len(topic["Examples"]) <= 5
        assert all(isinstance(e, str) and len(e) <= 100 for e in topic["Examples"])


def test_los_nombres_de_tema_son_validos_para_el_servicio():
    import re

    for topic in GUARDRAIL["TopicPolicyConfig"]["TopicsConfig"]:
        assert re.fullmatch(r"[0-9a-zA-Z_ !?.-]{1,100}", topic["Name"])


def test_la_lambda_recibe_el_guardrail_y_su_version():
    env = TEMPLATE["Globals"]["Function"]["Environment"]["Variables"]
    assert "GUARDRAIL_ID" in env and "GUARDRAIL_VERSION" in env


def test_el_rol_de_la_lambda_puede_aplicar_el_guardrail_y_sus_perfiles():
    statements = TEMPLATE["Resources"]["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
    apply = next(s for s in statements if s["Sid"] == "ApplyGuardrail")
    assert apply["Action"] == ["bedrock:ApplyGuardrail"]
    assert len(apply["Resource"]) == 4  # el guardrail y su perfil en tres regiones


@pytest.mark.parametrize("sid", ["InterviewTableAccess", "ApplyGuardrail", "InvokeNova"])
def test_las_politicas_de_la_lambda_no_usan_comodines_de_accion(sid):
    statements = TEMPLATE["Resources"]["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
    statement = next(s for s in statements if s["Sid"] == sid)
    assert all("*" not in action for action in statement["Action"])


# ---------- Task 7: autenticación, CORS y límites ----------

RESOURCES = TEMPLATE["Resources"]
API = RESOURCES["Api"]["Properties"]
FUNCTION = RESOURCES["ApiFunction"]["Properties"]


def test_el_identity_pool_no_admite_identidades_anonimas():
    pool = RESOURCES["IdentityPool"]["Properties"]
    assert pool["AllowUnauthenticatedIdentities"] is False
    (provider,) = pool["CognitoIdentityProviders"]
    assert provider["ServerSideTokenCheck"] is True


def test_solo_hay_rol_autenticado_en_el_identity_pool():
    roles = RESOURCES["IdentityPoolRoles"]["Properties"]["Roles"]
    assert list(roles) == ["authenticated"]


def test_el_rol_autenticado_solo_lo_asumen_identidades_autenticadas_de_este_pool():
    trust = RESOURCES["AuthenticatedRole"]["Properties"]["AssumeRolePolicyDocument"]["Statement"][0]
    assert trust["Principal"] == {"Federated": "cognito-identity.amazonaws.com"}
    assert trust["Action"] == "sts:AssumeRoleWithWebIdentity"
    assert trust["Condition"]["StringEquals"]["cognito-identity.amazonaws.com:aud"] == {
        "Ref": "IdentityPool"
    }
    assert (
        trust["Condition"]["ForAnyValue:StringLike"]["cognito-identity.amazonaws.com:amr"]
        == "authenticated"
    )


def test_el_rol_autenticado_solo_puede_invocar_las_rutas_de_sesiones():
    (policy,) = RESOURCES["AuthenticatedRole"]["Properties"]["Policies"]
    (statement,) = policy["PolicyDocument"]["Statement"]
    assert statement["Action"] == "execute-api:Invoke"
    suffixes = sorted(r["Sub"].split("${StageName}/")[1] for r in statement["Resource"])
    assert suffixes == [
        "GET/sessions", "GET/sessions/*", "POST/sessions", "POST/sessions/*/answer",
        "POST/sessions/*/follow-up-answer",
    ]
    assert not any("health" in r["Sub"] for r in statement["Resource"])  # /health es público


def test_las_rutas_exigen_aws_iam_por_defecto():
    auth = API["Auth"]
    assert auth["DefaultAuthorizer"] == "AWS_IAM"
    assert auth["InvokeRole"] == "NONE"  # API Gateway no invoca la Lambda con las credenciales del usuario
    assert auth["AddDefaultAuthorizerToCorsPreflight"] is False  # el preflight no lleva firma


def test_solo_health_es_publico():
    events = FUNCTION["Events"]
    public = [name for name, e in events.items() if e["Properties"].get("Auth", {}).get("Authorizer") == "NONE"]
    assert public == ["Health"]
    assert events["Health"]["Properties"]["Path"] == "/health"
    assert events["Health"]["Properties"]["Method"] == "GET"
    assert "Auth" not in events["Root"]["Properties"]  # el proxy usa el autorizador por defecto


CORS_ORIGIN = {
    "If": [
        "CustomCorsOrigin",
        {"Sub": "'${CorsAllowedOrigin}'"},
        {"Sub": "'https://${FrontendDistribution.DomainName}'"},
    ]
}


def test_cors_usa_un_origen_concreto_y_nunca_el_comodin():
    # Por defecto el origen es el dominio de CloudFront; con CorsAllowedOrigin se sustituye (desarrollo local).
    assert API["Cors"]["AllowOrigin"] == CORS_ORIGIN
    assert TEMPLATE["Parameters"]["CorsAllowedOrigin"]["Default"] == ""
    assert "*" not in str(TEMPLATE["Parameters"]["CorsAllowedOrigin"].get("AllowedPattern", ""))
    for header in ("Authorization", "X-Amz-Date", "X-Amz-Security-Token", "Content-Type"):
        assert header in API["Cors"]["AllowHeaders"]
    for response in ("DEFAULT_4XX", "DEFAULT_5XX"):
        headers = API["GatewayResponses"][response]["ResponseParameters"]["Headers"]
        assert headers["Access-Control-Allow-Origin"] == CORS_ORIGIN


def test_el_throttling_del_stage_sigue_configurado():
    (settings,) = API["MethodSettings"]
    assert (settings["ThrottlingRateLimit"], settings["ThrottlingBurstLimit"]) == (10, 20)


def test_la_lambda_recibe_los_limites_y_el_origen_de_cors():
    env = TEMPLATE["Globals"]["Function"]["Environment"]["Variables"]
    assert env["CORS_ALLOW_ORIGINS"] == {
        "If": ["CustomCorsOrigin", {"Ref": "CorsAllowedOrigin"}, {"Sub": "https://${FrontendDistribution.DomainName}"}]
    }
    assert env["RATE_MAX_SESSIONS_PER_HOUR"] == {"Ref": "MaxSessionsPerHour"}
    assert env["RATE_MAX_MODEL_CALLS_PER_HOUR"] == {"Ref": "MaxModelCallsPerHour"}
    params = TEMPLATE["Parameters"]
    assert (params["MaxSessionsPerHour"]["Default"], params["MaxModelCallsPerHour"]["Default"]) == (10, 60)


def test_el_cliente_del_user_pool_es_publico_y_sin_flujos_de_contrasena_en_claro():
    client = RESOURCES["UserPoolClient"]["Properties"]
    assert client["GenerateSecret"] is False
    flows = client["ExplicitAuthFlows"]
    assert "ALLOW_USER_SRP_AUTH" in flows and "ALLOW_REFRESH_TOKEN_AUTH" in flows
    assert "ALLOW_USER_PASSWORD_AUTH" not in flows  # la contraseña no viaja en claro
    assert client["PreventUserExistenceErrors"] == "ENABLED"
    assert client["EnableTokenRevocation"] is True


def test_el_user_pool_exige_email_y_una_contrasena_robusta():
    pool = RESOURCES["UserPool"]["Properties"]
    assert pool["UsernameAttributes"] == ["email"]
    assert pool["AutoVerifiedAttributes"] == ["email"]
    policy = pool["Policies"]["PasswordPolicy"]
    assert policy["MinimumLength"] >= 10
    assert all(policy[k] for k in ("RequireLowercase", "RequireUppercase", "RequireNumbers"))


def test_las_salidas_para_el_frontend():
    for output in ("ApiUrl", "UserPoolId", "UserPoolClientId", "IdentityPoolId", "AwsRegion"):
        assert output in TEMPLATE["Outputs"]


# ---------- Task 9: alojamiento del frontend (S3 + CloudFront) ----------
BUCKET = RESOURCES["FrontendBucket"]["Properties"]
DISTRIBUTION = RESOURCES["FrontendDistribution"]["Properties"]["DistributionConfig"]
HEADERS = RESOURCES["FrontendHeadersPolicy"]["Properties"]["ResponseHeadersPolicyConfig"]


def test_el_bucket_del_frontend_es_privado_y_cifrado():
    assert all(BUCKET["PublicAccessBlockConfiguration"].values())
    assert len(BUCKET["PublicAccessBlockConfiguration"]) == 4
    assert BUCKET["OwnershipControls"]["Rules"][0]["ObjectOwnership"] == "BucketOwnerEnforced"
    (rule,) = BUCKET["BucketEncryption"]["ServerSideEncryptionConfiguration"]
    assert rule["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256"


def test_solo_cloudfront_de_esta_distribucion_lee_el_bucket_y_se_exige_tls():
    statements = {s["Sid"]: s for s in RESOURCES["FrontendBucketPolicy"]["Properties"]["PolicyDocument"]["Statement"]}
    allow = statements["AllowCloudFrontRead"]
    assert allow["Principal"] == {"Service": "cloudfront.amazonaws.com"}
    assert allow["Action"] == "s3:GetObject"
    assert "distribution/${FrontendDistribution}" in allow["Condition"]["StringEquals"]["AWS:SourceArn"]["Sub"]
    deny = statements["DenyInsecureTransport"]
    assert deny["Effect"] == "Deny"
    assert deny["Condition"]["Bool"]["aws:SecureTransport"] == "false"


def test_cloudfront_usa_oac_y_fuerza_https():
    oac = RESOURCES["FrontendOriginAccessControl"]["Properties"]["OriginAccessControlConfig"]
    assert (oac["SigningBehavior"], oac["SigningProtocol"], oac["OriginAccessControlOriginType"]) == ("always", "sigv4", "s3")
    (origin,) = DISTRIBUTION["Origins"]
    assert origin["OriginAccessControlId"] == {"GetAtt": "FrontendOriginAccessControl.Id"}
    assert origin["S3OriginConfig"]["OriginAccessIdentity"] == ""
    behavior = DISTRIBUTION["DefaultCacheBehavior"]
    assert behavior["ViewerProtocolPolicy"] == "redirect-to-https"
    assert behavior["AllowedMethods"] == ["GET", "HEAD"]
    assert DISTRIBUTION["DefaultRootObject"] == "index.html"


def test_las_rutas_del_navegador_vuelven_a_index_html():
    errors = {e["ErrorCode"]: e for e in DISTRIBUTION["CustomErrorResponses"]}
    assert set(errors) == {403, 404}
    for error in errors.values():
        assert (error["ResponsePagePath"], error["ResponseCode"], error["ErrorCachingMinTTL"]) == ("/index.html", 200, 0)


def test_las_cabeceras_de_seguridad_del_frontend():
    security = HEADERS["SecurityHeadersConfig"]
    csp = security["ContentSecurityPolicy"]["ContentSecurityPolicy"]["Sub"]
    for directive in ("default-src 'self'", "script-src 'self'", "object-src 'none'", "frame-ancestors 'none'"):
        assert directive in csp
    connect = next(d for d in csp.split(";") if d.strip().startswith("connect-src"))
    assert "cognito-idp." in connect and "cognito-identity." in connect and "execute-api" in connect
    assert "*" not in connect.replace("https://*.execute-api", "")
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert security["ContentTypeOptions"]["Override"] is True
    assert security["FrameOptions"]["FrameOption"] == "DENY"
    assert security["StrictTransportSecurity"]["AccessControlMaxAgeSec"] >= 31536000


def test_las_salidas_del_frontend():
    for output in ("FrontendUrl", "FrontendBucketName", "FrontendDistributionId"):
        assert output in TEMPLATE["Outputs"]


# ---------- Task 10: observabilidad y mínimo privilegio ----------
FUNCTION = RESOURCES["ApiFunction"]["Properties"]


def test_la_lambda_solo_tiene_las_acciones_previstas():
    """RS5.3: InvokeModel, ApplyGuardrail y las acciones de la tabla. Nada más."""
    actions = set()
    for policy in FUNCTION["Policies"]:
        for statement in policy["Statement"]:
            assert statement["Effect"] == "Allow"
            raw = statement["Action"]
            actions |= set(raw if isinstance(raw, list) else [raw])
    assert actions == {
        "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query",
        "bedrock:ApplyGuardrail", "bedrock:InvokeModel",
    }


def test_la_lambda_solo_usa_politicas_en_linea():
    # Sin plantillas de políticas ni ARNs administrados: SAM solo añade AWSLambdaBasicExecutionRole (logs).
    assert all(isinstance(p, dict) and set(p) == {"Version", "Statement"} for p in FUNCTION["Policies"])


def test_las_politicas_de_dynamodb_estan_limitadas_a_la_tabla_y_su_indice():
    (statement,) = [s for p in FUNCTION["Policies"] for s in p["Statement"] if s["Sid"] == "InterviewTableAccess"]
    assert statement["Resource"] == [{"GetAtt": "InterviewTable.Arn"}, {"Sub": "${InterviewTable.Arn}/index/GSI1"}]
    assert "*" not in str(statement["Resource"])


def test_los_filtros_de_metricas_leen_el_log_json_de_la_lambda():
    filters = {n: r["Properties"] for n, r in RESOURCES.items() if r["Type"] == "AWS::Logs::MetricFilter"}
    assert set(filters) == {"InjectionAttemptsMetricFilter", "UserBlockedMetricFilter", "ModelCallsMetricFilter"}
    for props in filters.values():
        assert props["LogGroupName"] == {"Ref": "ApiFunctionLogGroup"}
        assert props["MetricTransformations"][0]["MetricNamespace"] == "InterviewCopilot"
    patterns = {p["MetricTransformations"][0]["MetricName"]: p["FilterPattern"] for p in filters.values()}
    assert '$.event = "guardrail_blocked"' in patterns["InjectionAttempts"] and "$.counted IS TRUE" in patterns["InjectionAttempts"]
    assert '$.event = "user_blocked"' in patterns["BlockedRequests"]
    assert '$.event = "model_call"' in patterns["ModelCalls"]


def test_las_alarmas_notifican_al_tema_y_no_se_activan_sin_datos():
    alarms = {n: r["Properties"] for n, r in RESOURCES.items() if r["Type"] == "AWS::CloudWatch::Alarm"}
    assert set(alarms) == {"Api5xxAlarm", "InjectionAttemptsAlarm", "ModelSpendAlarm"}
    for alarm in alarms.values():
        assert alarm["AlarmActions"] == [{"Ref": "AlarmTopic"}]
        assert alarm["TreatMissingData"] == "notBreaching"
    assert alarms["Api5xxAlarm"]["MetricName"] == "5XXError" and alarms["Api5xxAlarm"]["Namespace"] == "AWS/ApiGateway"


def test_la_alarma_de_5xx_apunta_a_la_api_por_su_nombre():
    assert API["Name"] == {"Sub": "${AWS::StackName}-api"}
    dims = {d["Name"]: d["Value"] for d in RESOURCES["Api5xxAlarm"]["Properties"]["Dimensions"]}
    assert dims == {"ApiName": {"Sub": "${AWS::StackName}-api"}, "Stage": {"Ref": "StageName"}}


def test_la_suscripcion_por_correo_es_opcional():
    assert RESOURCES["AlarmEmailSubscription"]["Condition"] == "HasAlertEmail"
    assert TEMPLATE["Parameters"]["AlertEmail"]["Default"] == ""
