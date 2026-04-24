#!/usr/bin/env bash
# deploy.sh — Full deploy pipeline (run from WSL)
# Usage:
#   /bin/bash deploy.sh              # full deploy (all steps)
#   /bin/bash deploy.sh --from-step 3  # skip to AgentCore deploy only
set -euo pipefail

REGION="${AWS_DEFAULT_REGION:-us-east-1}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
FROM_STEP=1

# Parse --from-step argument
while [[ $# -gt 0 ]]; do
  case "$1" in
    --from-step) FROM_STEP="$2"; shift 2 ;;
    *) echo "Unknown arg: $1"; exit 1 ;;
  esac
done

echo "========================================"
echo " Stock Agent — Full Deploy (from step $FROM_STEP)"
echo "========================================"

# ── Read Terraform outputs (always needed) ────────────────────────────────
pushd infra > /dev/null
if [ "$FROM_STEP" -le 1 ]; then
  echo ""
  echo "[1/4] Applying Terraform..."
  terraform init -upgrade -input=false
  terraform apply -auto-approve -input=false
else
  echo ""
  echo "[1/4] Skipping Terraform (reading existing outputs)..."
fi

ECR_URL=$(terraform output -raw ecr_repository_url)
ROLE_ARN=$(terraform output -raw agentcore_role_arn)
POOL_ID=$(terraform output -raw cognito_user_pool_id)
CLIENT_ID=$(terraform output -raw cognito_client_id)
ACCOUNT_ID=$(terraform output -raw aws_account_id)
popd > /dev/null

echo "  ECR URL  : $ECR_URL"
echo "  Role ARN : $ROLE_ARN"

# ── 2. Docker build & push ─────────────────────────────────────────────────
if [ "$FROM_STEP" -le 2 ]; then
  echo ""
  echo "[2/4] Building & pushing Docker image..."

  aws ecr get-login-password --region "$REGION" \
    | docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"

  docker buildx build \
    --platform linux/arm64 \
    --build-arg AWS_DEFAULT_REGION="$REGION" \
    -t "${ECR_URL}:${IMAGE_TAG}" \
    --push \
    .

  echo "  Image pushed: ${ECR_URL}:${IMAGE_TAG}"
else
  echo ""
  echo "[2/4] Skipping Docker build."
fi

# ── 3. Deploy AgentCore Runtime ───────────────────────────────────────────
if [ "$FROM_STEP" -le 3 ]; then
  echo ""
  echo "[3/4] Deploying to AgentCore Runtime..."

  PYTHON="${PWD}/.venv/bin/python"
  [ -f "$PYTHON" ] || PYTHON="python3"

  "$PYTHON" deploy_agentcore.py \
    --ecr-image "${ECR_URL}:${IMAGE_TAG}" \
    --role-arn "$ROLE_ARN" \
    --region "$REGION"
fi

# ── 4. Save config for notebook ───────────────────────────────────────────
echo ""
echo "[4/4] Saving config..."
cat > config.json <<EOF
{
  "cognito_user_pool_id": "${POOL_ID}",
  "cognito_client_id": "${CLIENT_ID}",
  "aws_region": "${REGION}",
  "ecr_image": "${ECR_URL}:${IMAGE_TAG}",
  "role_arn": "${ROLE_ARN}"
}
EOF
echo "  Saved to config.json"

echo ""
echo "Deploy complete!"
echo "   Next: open notebook/demo.ipynb and run all cells."
