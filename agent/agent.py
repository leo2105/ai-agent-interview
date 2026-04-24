"""LangGraph ReAct agent with stock tools and Amazon document RAG."""
import os
from functools import lru_cache

from langchain_aws import ChatBedrockConverse
from langchain_community.vectorstores import FAISS
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from knowledge_base.build_index import INDEX_PATH, build_index
from tools.stock_tools import retrieve_historical_stock_price, retrieve_realtime_stock_price

AWS_REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
# Nova Lite: cheapest Bedrock model with tool use support
MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0")


@lru_cache(maxsize=1)
def get_vectorstore() -> FAISS:
    """Load (or build) the FAISS index. Cached for the lifetime of the process."""
    return build_index(force=False)


@tool
def search_amazon_documents(query: str) -> str:
    """Search Amazon financial reports (Annual Report 2024, Q2/Q3 2025 Earnings) for
    information about Amazon's business, AI strategy, analyst predictions, financials,
    office space, and other details not available from stock price APIs.
    
    Args:
        query: Natural language question or keywords to search in the documents.
    
    Returns:
        Relevant excerpts from the financial documents.
    """
    vectorstore = get_vectorstore()
    docs = vectorstore.similarity_search(query, k=5)
    if not docs:
        return "No relevant information found in the documents."

    parts = []
    for i, doc in enumerate(docs, 1):
        source = doc.metadata.get("source", "unknown")
        page = doc.metadata.get("page", "?")
        parts.append(f"[Source: {source}, page {page}]\n{doc.page_content.strip()}")

    return "\n\n---\n\n".join(parts)


def build_agent():
    """Build the LangGraph ReAct agent."""
    llm = ChatBedrockConverse(
        model=MODEL_ID,
        region_name=AWS_REGION,
        max_tokens=2048,
    )

    tools = [
        retrieve_realtime_stock_price,
        retrieve_historical_stock_price,
        search_amazon_documents,
    ]

    system_prompt = (
        "You are a financial AI assistant specialized in Amazon (AMZN) stock analysis. "
        "You have access to:\n"
        "1. retrieve_realtime_stock_price: Get current stock price for any ticker.\n"
        "2. retrieve_historical_stock_price: Get historical OHLCV data for any ticker.\n"
        "3. search_amazon_documents: Search Amazon's 2024 Annual Report and Q2/Q3 2025 "
        "Earnings Releases for business information, analyst commentary, AI strategy, "
        "financials, and other company details.\n\n"
        "Always use the most appropriate tool(s) to answer the user's question accurately. "
        "Provide clear, concise, and data-driven responses."
    )

    agent = create_react_agent(llm, tools, state_modifier=system_prompt)
    return agent


# Singleton agent instance
_agent = None


def get_agent():
    global _agent
    if _agent is None:
        _agent = build_agent()
    return _agent
