import boto3, json

client = boto3.client("bedrock", region_name="us-east-1")
resp = client.list_foundation_models()
models = resp.get("modelSummaries", [])

relevant = [m for m in models if any(k in m["modelId"].lower() for k in ["nova", "titan-embed"])]
for m in relevant:
    print(m["modelId"])
