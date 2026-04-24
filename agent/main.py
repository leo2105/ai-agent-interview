"""
FastAPI application for Amazon Bedrock AgentCore Runtime.
Exposes the required /invocations and /ping endpoints.
"""
import json
import logging
import os
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage
from langfuse.callback import CallbackHandler as LangfuseCallbackHandler

from agent import get_agent

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Stock Agent", version="1.0.0")


@app.on_event("startup")
async def startup_event():
    """Pre-load the FAISS index and warm up the agent on startup."""
    logger.info("Building / loading knowledge base index...")
    from agent import get_agent
    from knowledge_base.build_index import build_index
    build_index(force=False)
    get_agent()
    logger.info("Agent ready.")
    if os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"):
        logger.info(
            "Langfuse habilitado (host=%s)",
            os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com"),
        )
    else:
        logger.warning(
            "Langfuse desactivado: faltan LANGFUSE_PUBLIC_KEY o LANGFUSE_SECRET_KEY en el runtime."
        )

# ---------------------------------------------------------------------------
# Langfuse observability setup
# ---------------------------------------------------------------------------
def get_langfuse_handler() -> LangfuseCallbackHandler | None:
    public_key = os.environ.get("LANGFUSE_PUBLIC_KEY")
    secret_key = os.environ.get("LANGFUSE_SECRET_KEY")
    host = os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com")

    if not public_key or not secret_key:
        logger.warning("Langfuse keys not set — observability disabled.")
        return None

    return LangfuseCallbackHandler(
        public_key=public_key,
        secret_key=secret_key,
        host=host,
    )


def _flush_langfuse(handler: LangfuseCallbackHandler | None) -> None:
    """En procesos cortos (p. ej. invocación AgentCore) hay que vaciar la cola del SDK."""
    if handler is None:
        return
    try:
        from langfuse import get_client

        get_client().flush()
    except Exception:
        client = getattr(handler, "langfuse", None) or getattr(handler, "client", None)
        if client is not None and hasattr(client, "flush"):
            try:
                client.flush()
            except Exception:
                logger.debug("Langfuse flush falló", exc_info=True)


# ---------------------------------------------------------------------------
# Streaming helper
# ---------------------------------------------------------------------------
async def stream_agent_response(user_message: str, session_id: str) -> AsyncGenerator[str, None]:
    """Stream agent events as Server-Sent Events (SSE)."""
    agent = get_agent()
    langfuse_handler = get_langfuse_handler()

    config = {"configurable": {"thread_id": session_id}}
    if langfuse_handler:
        config["callbacks"] = [langfuse_handler]

    inputs = {"messages": [HumanMessage(content=user_message)]}

    try:
        async for event in agent.astream(inputs, config=config, stream_mode="values"):
            last_message = event["messages"][-1]
            # Solo la respuesta final del modelo: texto plano, sin tool_calls ni bloques Converse (list).
            if not isinstance(last_message, AIMessage):
                continue
            if getattr(last_message, "tool_calls", None):
                continue
            content = last_message.content
            if not isinstance(content, str) or not content.strip():
                continue
            chunk = {"type": "message", "content": content}
            yield f"data: {json.dumps(chunk)}\n\n"

        yield "data: {\"type\": \"done\"}\n\n"

    except Exception as e:
        logger.error(f"Agent error: {e}", exc_info=True)
        yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
    finally:
        _flush_langfuse(langfuse_handler)


# ---------------------------------------------------------------------------
# Required AgentCore endpoints
# ---------------------------------------------------------------------------
@app.get("/ping")
async def ping():
    """Health check endpoint required by AgentCore Runtime."""
    return {"status": "healthy"}


@app.post("/invocations")
async def invocations(request: Request):
    """
    Main inference endpoint required by AgentCore Runtime.
    Accepts JSON body: {"input": {"prompt": "...", "session_id": "..."}}
    Returns a streaming SSE response.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    payload = body.get("input", body)
    user_message = payload.get("prompt") or payload.get("message") or payload.get("query")
    session_id = payload.get("session_id", "default-session")

    if not user_message:
        raise HTTPException(status_code=400, detail="'prompt' field is required in the request body")

    logger.info(f"[session={session_id}] Received: {user_message[:100]}")

    return StreamingResponse(
        stream_agent_response(user_message, session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# Local development entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8080, reload=False)
