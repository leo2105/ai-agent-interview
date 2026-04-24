"""
Creates or updates the Amazon Bedrock AgentCore Runtime.
Called from deploy.sh after the Docker image is pushed to ECR.
"""
import argparse
import json
import os
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

RUNTIME_NAME = "stock_agent_runtime"


def _load_dotenv() -> None:
    """Carga claves del .env raíz si existen (no pisa variables ya definidas en el entorno)."""
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _runtime_environment_variables() -> dict[str, str] | None:
    """Variables que el contenedor necesita (Langfuse, modelo Bedrock). Sin claves no se envía el mapa."""
    _load_dotenv()
    keys = (
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_HOST",
        "BEDROCK_MODEL_ID",
    )
    out = {k: os.environ[k].strip() for k in keys if os.environ.get(k, "").strip()}
    return out if out else None


def find_existing_runtime(client, name: str) -> str | None:
    """Return the runtime ID if a runtime with the given name already exists."""
    try:
        resp = client.list_agent_runtimes()
        # API may use different key names — try all common variants
        items = (
            resp.get("agentRuntimeSummaries")
            or resp.get("agentRuntimes")
            or resp.get("runtimes")
            or []
        )
        for rt in items:
            rt_name = rt.get("agentRuntimeName") or rt.get("name") or ""
            if rt_name == name:
                return rt.get("agentRuntimeId") or rt.get("id")
    except ClientError as e:
        print(f"  Warning listing runtimes: {e}")
    return None


def get_status(rt: dict) -> str:
    return (
        rt.get("agentRuntimeStatus")
        or rt.get("status")
        or rt.get("agentRuntime", {}).get("status")
        or rt.get("agentRuntime", {}).get("agentRuntimeStatus")
        or "UNKNOWN"
    )


def deploy(ecr_image: str, role_arn: str, region: str):
    client = boto3.client("bedrock-agentcore-control", region_name=region)

    artifact = {"containerConfiguration": {"containerUri": ecr_image}}
    network_config = {"networkMode": "PUBLIC"}
    env_vars = _runtime_environment_variables()
    if env_vars:
        print(f"  Inyectando {len(env_vars)} variable(s) de entorno en el runtime (Langfuse / Bedrock).")
    else:
        print(
            "  Aviso: no hay LANGFUSE_* ni BEDROCK_MODEL_ID en el entorno ni en .env — "
            "el runtime no enviará trazas a Langfuse hasta que redeployees con esas claves."
        )

    runtime_id = find_existing_runtime(client, RUNTIME_NAME)

    if runtime_id:
        print(f"Updating existing runtime: {runtime_id}")
        kwargs = dict(
            agentRuntimeId=runtime_id,
            agentRuntimeArtifact=artifact,
            roleArn=role_arn,
            networkConfiguration=network_config,
        )
        if env_vars:
            kwargs["environmentVariables"] = env_vars
        client.update_agent_runtime(**kwargs)
    else:
        print(f"Creating new AgentCore runtime: {RUNTIME_NAME}")
        try:
            create_kwargs = dict(
                agentRuntimeName=RUNTIME_NAME,
                agentRuntimeArtifact=artifact,
                roleArn=role_arn,
                networkConfiguration=network_config,
            )
            if env_vars:
                create_kwargs["environmentVariables"] = env_vars
            resp = client.create_agent_runtime(**create_kwargs)
            runtime_id = resp.get("agentRuntimeId") or resp.get("id")
        except client.exceptions.ConflictException:
            # Race condition: already exists but wasn't found by list — fetch it
            print("  Runtime already exists, fetching ID...")
            resp = client.list_agent_runtimes()
            items = (
                resp.get("agentRuntimeSummaries")
                or resp.get("agentRuntimes")
                or resp.get("runtimes")
                or []
            )
            # Print available names to help debug
            print(f"  Available runtimes: {[r.get('agentRuntimeName') or r.get('name') for r in items]}")
            for rt in items:
                rt_name = rt.get("agentRuntimeName") or rt.get("name") or ""
                if rt_name == RUNTIME_NAME:
                    runtime_id = rt.get("agentRuntimeId") or rt.get("id")
                    break

        print(f"Runtime ID: {runtime_id}")

    # Poll until ACTIVE
    print("Waiting for runtime to become ACTIVE", end="", flush=True)
    status = "UNKNOWN"
    rt = {}
    for _ in range(60):
        time.sleep(10)
        rt = client.get_agent_runtime(agentRuntimeId=runtime_id)
        status = get_status(rt)
        print(f"  [{status}]", end="", flush=True)
        if status == "ACTIVE":
            break
        if any(s in status for s in ("FAILED", "DELETED")):
            print(f"\nFull response keys: {list(rt.keys())}")
            raise RuntimeError(f"Runtime deployment failed: {status}")
    print()

    endpoint = (
        rt.get("agentRuntimeEndpoint", {}).get("runtimeEndpointUrl", "")
        or rt.get("endpointUrl", "")
        or rt.get("agentRuntime", {}).get("agentRuntimeEndpoint", {}).get("runtimeEndpointUrl", "")
    )

    info = {
        "runtime_id": runtime_id,
        "runtime_arn": rt.get("agentRuntimeArn", ""),
        "runtime_name": RUNTIME_NAME,
        "runtime_endpoint": endpoint,
        "status": status,
    }
    with open("agentcore_runtime.json", "w") as f:
        json.dump(info, f, indent=2)
    print(f"Runtime info saved to agentcore_runtime.json")
    print(f"Endpoint: {endpoint or '(check AWS console)'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ecr-image", required=True)
    parser.add_argument("--role-arn", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    deploy(args.ecr_image, args.role_arn, args.region)
