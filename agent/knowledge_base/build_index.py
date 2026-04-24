"""
Downloads Amazon financial PDFs and builds a FAISS vector store.
Run once at Docker build time (or on first startup if index doesn't exist).
"""
import os
from pathlib import Path

import httpx
from langchain_community.document_loaders import PyPDFLoader
from langchain_aws import BedrockEmbeddings
from langchain_community.vectorstores import FAISS
from langchain.text_splitter import RecursiveCharacterTextSplitter

INDEX_PATH = Path(__file__).parent / "faiss_index"

DOCUMENTS = [
    {
        "url": "https://s2.q4cdn.com/299287126/files/doc_financials/2025/ar/Amazon-2024-Annual-Report.pdf",
        "name": "Amazon-2024-Annual-Report.pdf",
    },
    {
        "url": "https://s2.q4cdn.com/299287126/files/doc_financials/2025/q3/AMZN-Q3-2025-Earnings-Release.pdf",
        "name": "AMZN-Q3-2025-Earnings-Release.pdf",
    },
    {
        "url": "https://s2.q4cdn.com/299287126/files/doc_financials/2025/q2/AMZN-Q2-2025-Earnings-Release.pdf",
        "name": "AMZN-Q2-2025-Earnings-Release.pdf",
    },
]


def download_pdf(url: str, dest: Path) -> Path:
    if dest.exists():
        print(f"  Already downloaded: {dest.name}")
        return dest
    print(f"  Downloading {dest.name} ...")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
        r.raise_for_status()
        dest.write_bytes(r.read())
    print(f"  Saved {dest.stat().st_size // 1024} KB")
    return dest


def build_index(force: bool = False) -> FAISS:
    if INDEX_PATH.exists() and not force:
        print("FAISS index already exists, loading from disk.")
        embeddings = BedrockEmbeddings(
            model_id="amazon.titan-embed-text-v1",
            region_name=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"),
        )
        return FAISS.load_local(str(INDEX_PATH), embeddings, allow_dangerous_deserialization=True)

    pdf_dir = Path(__file__).parent / "pdfs"
    pdf_dir.mkdir(exist_ok=True)

    all_docs = []
    for doc_info in DOCUMENTS:
        dest = pdf_dir / doc_info["name"]
        download_pdf(doc_info["url"], dest)
        loader = PyPDFLoader(str(dest))
        pages = loader.load()
        for page in pages:
            page.metadata["source"] = doc_info["name"]
        all_docs.extend(pages)

    splitter = RecursiveCharacterTextSplitter(chunk_size=1500, chunk_overlap=200)
    chunks = splitter.split_documents(all_docs)
    print(f"Total chunks: {len(chunks)}")

    embeddings = BedrockEmbeddings(
        model_id="amazon.titan-embed-text-v1",
        region_name=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"),
    )

    print("Building FAISS index (this may take a few minutes) ...")
    vectorstore = FAISS.from_documents(chunks, embeddings)
    INDEX_PATH.mkdir(parents=True, exist_ok=True)
    vectorstore.save_local(str(INDEX_PATH))
    print("FAISS index saved.")
    return vectorstore


if __name__ == "__main__":
    build_index(force=False)
