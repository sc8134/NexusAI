"""
Tests for search API routes.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

from fastapi import status
from httpx import AsyncClient

from models.user import User
from models.workspace import Workspace, WorkspaceMember, WorkspaceRole
from models.document import Document
from models.chunk import Chunk
from services.vector_search import SearchResponse, SearchResult


@pytest.mark.integration
@pytest.mark.skip(reason="integration test — requires live PostgreSQL")
class TestSearchAPI:
    """Tests for search API endpoints."""
    
    @pytest.fixture
    def mock_search_service(self):
        """Mock vector search service."""
        service = AsyncMock()
        service.search = AsyncMock(return_value=SearchResponse(
            results=[],
            total_found=0,
            query="test",
            search_type="hybrid",
            latency_ms=50.0,
            embedding_latency_ms=10.0,
        ))
        service.get_index_stats = AsyncMock(return_value={
            "total_chunks": 100,
            "chunks_with_embeddings": 80,
            "embedding_coverage": 0.8,
            "indexes": [{"name": "ix_chunks_embedding_hnsw", "size": "10 MB"}],
            "embedding_dimensions": 768,
        })
        service.create_hnsw_index = AsyncMock(return_value=True)
        return service
    
    @pytest.mark.asyncio
    async def test_search_success(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace, mock_search_service):
        """Test successful search request."""
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={
                    "query": "machine learning",
                    "search_type": "hybrid",
                    "limit": 10,
                },
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["query"] == "test"
        assert data["search_type"] == "hybrid"
        assert "results" in data
        assert "latency_ms" in data
    
    @pytest.mark.asyncio
    async def test_search_semantic_type(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace, mock_search_service):
        """Test semantic search type."""
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={
                    "query": "test query",
                    "search_type": "semantic",
                    "limit": 5,
                },
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        # Verify search was called with semantic type
        mock_search_service.search.assert_called_once()
        call_args = mock_search_service.search.call_args
        assert call_args[1]["search_type"] == "semantic"
    
    @pytest.mark.asyncio
    async def test_search_keyword_type(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace, mock_search_service):
        """Test keyword search type."""
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={
                    "query": "test query",
                    "search_type": "keyword",
                },
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        call_args = mock_search_service.search.call_args
        assert call_args[1]["search_type"] == "keyword"
    
    @pytest.mark.asyncio
    async def test_search_with_document_filter(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace, mock_search_service):
        """Test search with document ID filter."""
        doc_ids = [uuid4(), uuid4()]
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={
                    "query": "test query",
                    "document_ids": [str(d) for d in doc_ids],
                },
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        call_args = mock_search_service.search.call_args
        assert call_args[1]["document_ids"] == doc_ids
    
    @pytest.mark.asyncio
    async def test_search_with_similarity_threshold(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace, mock_search_service):
        """Test search with similarity threshold."""
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={
                    "query": "test query",
                    "similarity_threshold": 0.7,
                },
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        call_args = mock_search_service.search.call_args
        assert call_args[1]["similarity_threshold"] == 0.7
    
    @pytest.mark.asyncio
    async def test_search_invalid_workspace(self, client: AsyncClient, auth_headers: dict, mock_search_service):
        """Test search with invalid workspace."""
        invalid_ws_id = uuid4()
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={invalid_ws_id}",
                json={"query": "test"},
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_404_NOT_FOUND
    
    @pytest.mark.asyncio
    async def test_search_unauthorized(self, client: AsyncClient, test_workspace: Workspace, mock_search_service):
        """Test search without authentication."""
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "test"},
            )
        
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
    
    @pytest.mark.asyncio
    async def test_search_forbidden(self, client: AsyncClient, test_workspace: Workspace, mock_search_service, db_session):
        """Test search without workspace access."""
        # Create another user
        from core.security import get_password_hash
        other_user = User(
            email="other@example.com",
            password_hash=get_password_hash("password123"),
            is_active=True,
            is_verified=True,
        )
        db_session.add(other_user)
        await db_session.commit()
        await db_session.refresh(other_user)
        
        # Login as other user
        response = await client.post(
            "/api/v1/auth/login",
            data={"username": "other@example.com", "password": "password123"},
        )
        token = response.json()["access_token"]
        other_headers = {"Authorization": f"Bearer {token}"}
        
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "test"},
                headers=other_headers,
            )
        
        assert response.status_code == status.HTTP_403_FORBIDDEN
    
    @pytest.mark.asyncio
    async def test_search_validation_errors(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace, mock_search_service):
        """Test search request validation."""
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            # Empty query
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": ""},
                headers=auth_headers,
            )
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            
            # Query too long
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "a" * 1001},
                headers=auth_headers,
            )
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            
            # Invalid search type
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "test", "search_type": "invalid"},
                headers=auth_headers,
            )
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            
            # Invalid limit
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "test", "limit": 0},
                headers=auth_headers,
            )
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "test", "limit": 101},
                headers=auth_headers,
            )
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    
    @pytest.mark.asyncio
    async def test_search_stats(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace, mock_search_service):
        """Test search stats endpoint."""
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.get(
                f"/api/v1/search/stats?workspace_id={test_workspace.id}",
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["total_chunks"] == 100
        assert data["chunks_with_embeddings"] == 80
        assert data["embedding_coverage"] == 0.8
        assert data["embedding_dimensions"] == 768
    
    @pytest.mark.asyncio
    async def test_create_hnsw_index_admin(self, client: AsyncClient, auth_headers: dict, test_user: User, db_session, mock_search_service):
        """Test creating HNSW index as admin."""
        # Make user admin
        test_user.role = "admin"
        await db_session.commit()
        
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                "/api/v1/search/reindex",
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["success"] is True
        mock_search_service.create_hnsw_index.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_create_hnsw_index_non_admin(self, client: AsyncClient, auth_headers: dict, test_user: User, db_session, mock_search_service):
        """Test creating HNSW index as non-admin (should fail)."""
        # User is regular user by default
        with patch("api.routes.search.get_vector_search_service", return_value=mock_search_service):
            response = await client.post(
                "/api/v1/search/reindex",
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.integration
@pytest.mark.skip(reason="integration test — requires live PostgreSQL")
class TestSearchAPIWithResults:
    """Tests for search API with actual results."""
    
    @pytest.mark.asyncio
    async def test_search_with_results(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace):
        """Test search returning results."""
        doc_id = uuid4()
        chunk_id = uuid4()
        
        doc = Document(
            id=doc_id,
            original_filename="test.pdf",
        )
        chunk = Chunk(
            id=chunk_id,
            document_id=doc_id,
            content="This is test content about machine learning.",
            chunk_index=0,
            token_count=50,
        )
        
        from services.vector_search import SearchResponse, SearchResult
        
        mock_service = AsyncMock()
        mock_service.search = AsyncMock(return_value=SearchResponse(
            results=[
                SearchResult(
                    chunk=chunk,
                    document=doc,
                    score=0.92,
                    search_type="hybrid",
                    rank=1,
                )
            ],
            total_found=1,
            query="machine learning",
            search_type="hybrid",
            latency_ms=45.0,
            embedding_latency_ms=12.0,
        ))
        
        with patch("api.routes.search.get_vector_search_service", return_value=mock_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "machine learning"},
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert len(data["results"]) == 1
        assert data["results"][0]["document_filename"] == "test.pdf"
        assert data["results"][0]["score"] == 0.92
        assert data["results"][0]["rank"] == 1
        assert "machine learning" in data["results"][0]["content"]


# Test search service integration
@pytest.mark.integration
@pytest.mark.skip(reason="integration test — requires live PostgreSQL")
class TestSearchServiceIntegration:
    """Integration tests for search service with API."""
    
    @pytest.mark.asyncio
    async def test_search_error_handling(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace):
        """Test API error handling when search service fails."""
        mock_service = AsyncMock()
        mock_service.search = AsyncMock(side_effect=Exception("Vector DB unavailable"))
        
        with patch("api.routes.search.get_vector_search_service", return_value=mock_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "test"},
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        data = response.json()
        assert data["code"] == "SEARCH_ERROR"
    
    @pytest.mark.asyncio
    async def test_search_response_structure(self, client: AsyncClient, auth_headers: dict, test_workspace: Workspace):
        """Test that search response has correct structure."""
        mock_service = AsyncMock()
        mock_service.search = AsyncMock(return_value=SearchResponse(
            results=[],
            total_found=0,
            query="test query",
            search_type="hybrid",
            latency_ms=100.0,
            embedding_latency_ms=20.0,
        ))
        
        with patch("api.routes.search.get_vector_search_service", return_value=mock_service):
            response = await client.post(
                f"/api/v1/search?workspace_id={test_workspace.id}",
                json={"query": "test query", "search_type": "hybrid", "limit": 10},
                headers=auth_headers,
            )
        
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        
        # Check all required fields
        assert "results" in data
        assert "total_found" in data
        assert "query" in data
        assert "search_type" in data
        assert "latency_ms" in data
        assert "embedding_latency_ms" in data
        
        assert data["query"] == "test query"
        assert data["search_type"] == "hybrid"
        assert isinstance(data["latency_ms"], (int, float))
        assert isinstance(data["embedding_latency_ms"], (int, float))