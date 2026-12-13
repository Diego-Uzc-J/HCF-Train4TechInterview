#!/usr/bin/env bash
# Verifica región, acceso a Nova y disponibilidad de Guardrails en Bedrock.
# Uso: scripts/check_bedrock.sh [region] [model-id]
set -u
REGION="${1:-${AWS_REGION:-$(aws configure get region)}}"
MODEL="${2:-us.amazon.nova-lite-v1:0}"

echo "Región: $REGION | Modelo: $MODEL"
aws sts get-caller-identity --query Arn --output text

echo "== Converse (invocación mínima)"
aws bedrock-runtime converse --region "$REGION" --model-id "$MODEL" \
  --messages '[{"role":"user","content":[{"text":"Di hola"}]}]' \
  --inference-config maxTokens=10 \
  --query 'output.message.content[0].text' --output text 2>&1 | head -3

echo "== Guardrails: list-guardrails"
aws bedrock list-guardrails --region "$REGION" --query 'guardrails[].name' --output text 2>&1 | head -3

echo "== Guardrails: ApplyGuardrail (id inexistente; un error de validación indica que la API existe)"
aws bedrock-runtime apply-guardrail --region "$REGION" \
  --guardrail-identifier does-not-exist --guardrail-version DRAFT --source INPUT \
  --content '[{"text":{"text":"hola"}}]' 2>&1 | head -3
