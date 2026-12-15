"""Phase 6.4 — Tenant-isolated RAG MCP tools reusing Phase 5 RAG pipeline."""

from typing import Any

from fastapi import HTTPException
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from backend.app.integrations.groq_client import sanitize_untrusted_text
from backend.app.mcp.auth import get_current_mcp_caller, open_mcp_db_session
from backend.app.models.evidence import Evidence
from backend.app.rag.retrieval_service import answer_evidence_question
from backend.app.rag.vector_store_service import search_vectors
from backend.app.services.phase5_rag import EmbeddingUnavailable, get_embedding_provider


def _retrieve_org_chunks(
    *,
    organization_id: int,
    query: str,
    document_id: int | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        raise ToolError("Query text must not be empty.")
    k = max(1, min(20, int(top_k)))

    with open_mcp_db_session() as db:
        doc_query = db.query(Evidence).filter(Evidence.organization_id == organization_id)
        if document_id is not None:
            doc_query = doc_query.filter(Evidence.id == document_id)
        authorized_docs = {doc.id: doc for doc in doc_query.all()}
        if document_id is not None and document_id not in authorized_docs:
            raise ToolError("Document not found.")

    try:
        provider = get_embedding_provider()
        query_vector = provider.encode([cleaned_query])[0]
        hits = search_vectors(
            organization_id=organization_id,
            query_vector=query_vector,
            top_k=k,
            document_id=document_id,
            min_score=0.05,
        )
    except (EmbeddingUnavailable, RuntimeError, ValueError) as err:
        raise ToolError(str(err)) from err

    authorized_hits = [h for h in hits if h.get("document_id") in authorized_docs]
    chunks = [
        {
            "document_id": int(hit["document_id"]),
            "document_name": authorized_docs[int(hit["document_id"])].document_name,
            "page_number": hit.get("page_number"),
            "similarity_score": float(hit.get("similarity_score", 0.0)),
            "excerpt": sanitize_untrusted_text(hit.get("text", ""), max_chars=800),
            "preview_url": f"/documents/{hit['document_id']}/preview",
            "chunk_hash": hit.get("chunk_hash"),
        }
        for hit in authorized_hits
    ]
    return {
        "organization_id": organization_id,
        "query": cleaned_query,
        "embedding_model": provider.model_name,
        "embedding_dimension": provider.dimension,
        "retrieved_chunks": len(chunks),
        "chunks": chunks,
    }


def register_rag_tools(mcp: FastMCP) -> None:
    @mcp.tool(
        name="search_evidence_rag",
        description="Ask a natural-language question over this organization's indexed evidence documents with grounded citations.",
    )
    def search_evidence_rag(question: str, top_k: int = 5) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            try:
                return answer_evidence_question(
                    db=db,
                    organization_id=caller.organization_id,
                    actor_email=caller.email,
                    question=question,
                    top_k=top_k,
                    document_id=None,
                )
            except HTTPException as err:
                raise ToolError(str(err.detail)) from err

    @mcp.tool(
        name="search_document_rag",
        description="Ask a natural-language question scoped to one authorized document in this organization.",
    )
    def search_document_rag(document_id: int, question: str, top_k: int = 5) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            try:
                return answer_evidence_question(
                    db=db,
                    organization_id=caller.organization_id,
                    actor_email=caller.email,
                    question=question,
                    top_k=top_k,
                    document_id=document_id,
                )
            except HTTPException as err:
                raise ToolError(str(err.detail)) from err

    @mcp.tool(
        name="retrieve_relevant_chunks",
        description="Retrieve similarity-ranked, sanitized evidence text chunks for a query without invoking an LLM.",
    )
    def retrieve_relevant_chunks(
        query: str,
        document_id: int | None = None,
        top_k: int = 5,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        return _retrieve_org_chunks(
            organization_id=caller.organization_id,
            query=query,
            document_id=document_id,
            top_k=top_k,
        )

    @mcp.tool(
        name="get_rag_sources",
        description="Return source document identifiers, page numbers, similarity scores, and preview URLs matching a query.",
    )
    def get_rag_sources(
        question: str,
        document_id: int | None = None,
        top_k: int = 5,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        result = _retrieve_org_chunks(
            organization_id=caller.organization_id,
            query=question,
            document_id=document_id,
            top_k=top_k,
        )
        return {
            "organization_id": caller.organization_id,
            "question": result["query"],
            "total_sources": result["retrieved_chunks"],
            "sources": result["chunks"],
        }
