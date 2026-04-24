# AgentCore requires linux/arm64
FROM --platform=linux/arm64 python:3.12-slim

WORKDIR /app

# uv — fast Python package installer (replaces pip)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# System deps for faiss-cpu
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install dependencies (cached layer — only re-runs if requirements.txt changes)
COPY agent/requirements.txt .
RUN uv pip install --system --no-cache -r requirements.txt

# Copy agent source code
COPY agent/ .

ARG AWS_DEFAULT_REGION=us-east-1
ENV AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION}

# The FAISS index is built on first startup via the FastAPI startup event.
# This avoids embedding AWS credentials in the image.

EXPOSE 8080

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
