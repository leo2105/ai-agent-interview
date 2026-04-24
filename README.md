# Stock Agent — AWS Bedrock AgentCore

AI agent that answers real-time and historical stock price queries, backed by Amazon financial documents (RAG).

## Architecture

```
User → Cognito Auth → AgentCore Runtime → FastAPI /invocations
                                              ↓
                                       LangGraph ReAct Agent
                                        ├── retrieve_realtime_stock_price (yfinance)
                                        ├── retrieve_historical_stock_price (yfinance)
                                        └── search_amazon_documents (FAISS + Bedrock Embeddings)
                                              ↓
                                         Langfuse (observability)
```

## Prerequisites

- Ubuntu 22.04 recommended
- AWS CLI configured (`aws configure`)
- Docker installed
- Terraform >= 1.6
- Python 3.10+
- Langfuse Cloud account (free tier) — https://cloud.langfuse.com

## Setup (in Ubuntu)

### 1. Install tools

**Terraform:**
```bash
sudo apt-get update && sudo apt-get install -y gnupg software-properties-common curl
curl -fsSL https://apt.releases.hashicorp.com/gpg | sudo gpg --dearmor -o /usr/share/keyrings/hashicorp-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] https://apt.releases.hashicorp.com $(lsb_release -cs) main" | sudo tee /etc/apt/sources.list.d/hashicorp.list
sudo apt-get update && sudo apt-get install -y terraform
terraform --version
```

**uv (fast Python package manager):**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env
uv --version
```

### 2. Environment variables

Create a `.env` file in the project root (never commit this):

```env
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com
# Si el proyecto está en Langfuse US Cloud, usa: https://us.cloud.langfuse.com
BEDROCK_MODEL_ID=anthropic.claude-3-5-sonnet-20241022-v2:0
AWS_DEFAULT_REGION=us-east-1
```

### 3. Enable Bedrock model access

In the AWS Console → Bedrock → Model access, enable:
- `Amazon Nova Lite` (Amazon) — cheapest model with tool use support
- `Titan Text Embeddings V1` (Amazon) — cheapest embedding model

### 4. Deploy everything

```bash
cd $PROJECT_ROOT
chmod +x deploy.sh
bash deploy.sh
```

This will:
1. Run `terraform apply` (creates Cognito, ECR, IAM roles)
2. Build the Docker image for `linux/arm64` and push to ECR
3. Create/update the AgentCore Runtime — lee `LANGFUSE_*` y `BEDROCK_MODEL_ID` desde tu `.env` (o variables de entorno) y las inyecta en el contenedor para que las trazas lleguen a Langfuse
4. Save `config.json` and `agentcore_runtime.json`

Si en Langfuse no ves trazas: confirma que el `.env` tiene las claves del **mismo proyecto** que miras en la UI, que `LANGFUSE_HOST` coincide con la región de la cuenta (EU vs `us.cloud.langfuse.com`), vuelve a ejecutar `deploy.sh` (paso 3) y espera unos segundos tras invocar el agente.

### 5. Run the demo notebook

```bash
cd $PROJECT_ROOT
uv pip install jupyter boto3
jupyter notebook notebook/demo.ipynb
```

## Project structure

```
interview/
├── infra/                  # Terraform infrastructure
│   ├── main.tf
│   ├── variables.tf
│   ├── cognito.tf
│   ├── ecr.tf
│   ├── iam.tf
│   └── outputs.tf
├── agent/                  # Python agent code
│   ├── main.py             # FastAPI app (/invocations, /ping)
│   ├── agent.py            # LangGraph ReAct agent
│   ├── requirements.txt
│   ├── tools/
│   │   ├── stock_tools.py  # yfinance tools
│   │   └── __init__.py
│   └── knowledge_base/
│       └── build_index.py  # Downloads PDFs + builds FAISS index
├── notebook/
│   └── demo.ipynb          # Demonstration notebook
├── Dockerfile
├── deploy.ps1              # Full deploy script (Windows)
├── deploy_agentcore.py     # Creates/updates AgentCore Runtime
└── README.md
```

## Local testing (before deploying to AWS)

```bash
cd /mnt/c/Users/LEOLE/Documents/personal_projects/interview

# Create virtual env and install deps with uv
uv venv .venv
source .venv/bin/activate
uv pip install -r agent/requirements.txt

# Load env vars
export $(grep -v '^#' .env | xargs)

cd agent
uvicorn main:app --host 0.0.0.0 --port 8080
```

Test with curl:

```bash
curl http://localhost:8080/ping
# → {"status":"healthy"}

curl -X POST http://localhost:8080/invocations \
  -H "Content-Type: application/json" \
  -d '{"input": {"prompt": "What is the stock price for Amazon right now?", "session_id": "test-1"}}'
```

## Cleanup

```bash
cd $PROJECT_ROOT/infra
terraform destroy
```

Also to delete the ECR repository:
```bash
aws ecr delete-repository --repository-name stock-agent-runtime --force --region us-east-1
```
