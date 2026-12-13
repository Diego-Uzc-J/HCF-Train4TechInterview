#!/usr/bin/env bash
# Despliegue completo: backend (SAM) + frontend (S3/CloudFront) + smoke test.
# Uso: scripts/deploy.sh [CORS_ORIGIN]
#   Sin argumento, el origen CORS es el dominio de CloudFront.
#   Con argumento (p. ej. http://localhost:5173) se permite ese único origen, para desarrollo local.
# SAM reutiliza los valores previos de los parámetros, así que CorsAllowedOrigin se envía siempre.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/.venv/bin:$PATH"
STACK="${STACK:-interview-copilot}"
REGION="${REGION:-us-east-2}"

PARAMS="$(mktemp --suffix=.yaml)"
trap 'rm -f "$PARAMS"' EXIT
printf 'CorsAllowedOrigin: "%s"\n' "${1:-}" > "$PARAMS"

sam build
sam deploy --parameter-overrides "file://$PARAMS"

# SAM no crea un deployment nuevo cuando solo cambia el origen CORS (el valor se resuelve en
# CloudFormation, no en la transformación), así que se fuerza para que el stage lo publique.
API_ID="$(aws cloudformation describe-stack-resource --stack-name "$STACK" --region "$REGION" \
  --logical-resource-id Api --query StackResourceDetail.PhysicalResourceId --output text)"
aws apigateway create-deployment --rest-api-id "$API_ID" --stage-name Prod --region "$REGION" \
  --description "Publicar configuración CORS" --query id --output text
sleep 30  # la propagación del stage tarda unos segundos

python scripts/deploy_frontend.py --stack "$STACK" --region "$REGION"
python scripts/smoke_test.py --stack "$STACK" --region "$REGION"
