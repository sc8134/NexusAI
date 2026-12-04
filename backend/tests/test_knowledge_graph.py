"""
Knowledge Graph tests — Phase 6.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from services.knowledge_graph import (
    extract_entities_from_text,
    build_co_occurrence_relationships,
    build_knowledge_graph,
    get_graph_data,
    get_entity_list,
)
from models.knowledge_graph import EntityType, RelationshipType


class TestEntityExtraction:
    """Test entity extraction from text."""

    def test_extract_proper_nouns(self):
        """Test extraction of proper nouns (capitalized multi-word phrases)."""
        text = "John Smith works at Microsoft Research in Seattle."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]

        assert "john smith" in names
        assert "microsoft research" in names

    def test_extract_acronyms(self):
        """Test extraction of acronyms as organizations/technologies."""
        text = "The API uses RAG and LLM models with NLP processing."
        entities = extract_entities_from_text(text)
        names = [e["name"] for e in entities]

        # Known acronyms should be technology
        assert "API" in names
        assert "RAG" in names
        assert "LLM" in names
        # Unknown acronyms should be organization
        assert "NLP" in names

    def test_extract_years(self):
        """Test extraction of years as dates."""
        text = "The project started in 2023 and launched in 2024."
        entities = extract_entities_from_text(text)
        names = [e["name"] for e in entities]

        assert "2023" in names
        assert "2024" in names
        # Check type is date
        for e in entities:
            if e["name"] in ["2023", "2024"]:
                assert e["entity_type"] == "date"

    def test_extract_technology_keywords(self):
        """Test extraction of technology keywords."""
        text = "We use Python and FastAPI with PostgreSQL and Docker."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]

        assert "python" in names
        assert "fastapi" in names
        assert "postgresql" in names
        assert "docker" in names

        # Check types
        for e in entities:
            if e["name"].lower() in ["python", "fastapi", "postgresql", "docker"]:
                assert e["entity_type"] == "technology"

    def test_extract_concept_patterns(self):
        """Test extraction of concept patterns."""
        text = "The architecture uses a pipeline for retrieval and generation."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]

        assert "architecture" in names
        assert "pipeline" in names
        assert "retrieval" in names
        assert "generation" in names

        for e in entities:
            if e["name"].lower() in ["architecture", "pipeline", "retrieval", "generation"]:
                assert e["entity_type"] == "concept"

    def test_frequency_counting(self):
        """Test that entity frequencies are counted correctly for multi-word proper nouns."""
        text = "John Smith works at Microsoft Research. John Smith likes Microsoft Azure."
        entities = extract_entities_from_text(text)

        john_entity = next((e for e in entities if e["name"].lower() == "john smith"), None)
        assert john_entity is not None
        assert john_entity["frequency"] == 2

        # Microsoft Research and Microsoft Azure are multi-word, should be extracted
        ms_research = next((e for e in entities if e["name"].lower() == "microsoft research"), None)
        assert ms_research is not None
        assert ms_research["frequency"] == 1

        ms_azure = next((e for e in entities if e["name"].lower() == "microsoft azure"), None)
        assert ms_azure is not None
        assert ms_azure["frequency"] == 1

    def test_case_insensitive_deduplication(self):
        """Test that entities are deduplicated case-insensitively (key is lowercased)."""
        text = "John Smith works at Microsoft Research. John Smith likes Microsoft Azure. John Smith uses Microsoft Azure."
        entities = extract_entities_from_text(text)

        # The regex matches proper case; deduplication uses lowercased keys
        john_entities = [e for e in entities if e["name"].lower() == "john smith"]
        assert len(john_entities) == 1
        assert john_entities[0]["frequency"] == 3

        ms_azure = next((e for e in entities if e["name"].lower() == "microsoft azure"), None)
        assert ms_azure is not None
        assert ms_azure["frequency"] == 2


class TestCoOccurrenceRelationships:
    """Test co-occurrence relationship building."""

    def test_build_relationships(self):
        """Test building co-occurrence relationships between entities."""
        entities = [
            {"name": "Python", "entity_type": "technology", "frequency": 5},
            {"name": "FastAPI", "entity_type": "technology", "frequency": 3},
            {"name": "PostgreSQL", "entity_type": "technology", "frequency": 2},
        ]
        relationships = build_co_occurrence_relationships(entities)

        # Should create relationships between all pairs
        assert len(relationships) == 3  # 3 choose 2 = 3

        # Check relationship structure
        for rel in relationships:
            assert "source_name" in rel
            assert "target_name" in rel
            assert rel["relationship_type"] == "co_occurs"
            assert rel["weight"] == 1.0

    def test_deduplication(self):
        """Test that duplicate relationships are not created."""
        entities = [
            {"name": "A", "entity_type": "technology", "frequency": 1},
            {"name": "B", "entity_type": "technology", "frequency": 1},
        ]
        # Call twice to simulate multiple chunks
        rels1 = build_co_occurrence_relationships(entities)
        rels2 = build_co_occurrence_relationships(entities)

        # Each call should produce the same unique relationships
        assert len(rels1) == 1
        assert len(rels2) == 1


class TestEntityTypes:
    """Test entity type enums."""

    def test_entity_type_values(self):
        """Test EntityType enum values."""
        assert EntityType.PERSON == "person"
        assert EntityType.ORGANIZATION == "organization"
        assert EntityType.LOCATION == "location"
        assert EntityType.CONCEPT == "concept"
        assert EntityType.TECHNOLOGY == "technology"
        assert EntityType.DATE == "date"
        assert EntityType.TOPIC == "topic"
        assert EntityType.OTHER == "other"

    def test_relationship_type_values(self):
        """Test RelationshipType enum values."""
        assert RelationshipType.MENTIONS == "mentions"
        assert RelationshipType.RELATED_TO == "related_to"
        assert RelationshipType.PART_OF == "part_of"
        assert RelationshipType.CREATED_BY == "created_by"
        assert RelationshipType.USED_BY == "used_by"
        assert RelationshipType.LOCATED_IN == "located_in"
        assert RelationshipType.CO_OCCURS == "co_occurs"


class TestKnowledgeGraphAPI:
    """Test knowledge graph API functions with mocked database."""

    @pytest.mark.asyncio
    async def test_build_knowledge_graph_no_chunks(self):
        """Test build_knowledge_graph with no chunks."""
        with patch("core.database.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_result = MagicMock()
            mock_result.scalars.return_value.all.return_value = []
            mock_session.execute.return_value = mock_result
            mock_db.return_value.__aenter__.return_value = mock_session

            result = await build_knowledge_graph(str(uuid4()))

            assert result["entities"] == 0
            assert result["relationships"] == 0
            assert "No indexed chunks found" in result["message"]

    @pytest.mark.asyncio
    async def test_get_graph_data_empty(self):
        """Test get_graph_data with no entities."""
        with patch("core.database.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_result = MagicMock()
            mock_result.scalars.return_value.all.return_value = []
            mock_session.execute.return_value = mock_result
            mock_db.return_value.__aenter__.return_value = mock_session

            result = await get_graph_data(str(uuid4()))

            assert result["nodes"] == []
            assert result["edges"] == []

    @pytest.mark.asyncio
    async def test_get_entity_list_empty(self):
        """Test get_entity_list with no entities."""
        with patch("core.database.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_result = MagicMock()
            mock_result.scalars.return_value.all.return_value = []
            mock_session.execute.return_value = mock_result
            mock_db.return_value.__aenter__.return_value = mock_session

            result = await get_entity_list(str(uuid4()))

            assert result == []


class TestEntityExtractionEdgeCases:
    """Test edge cases for entity extraction."""

    def test_empty_text(self):
        """Test extraction from empty text."""
        entities = extract_entities_from_text("")
        assert entities == []

    def test_short_text(self):
        """Test extraction from very short text."""
        entities = extract_entities_from_text("A B")
        # Single letters should be filtered out (min length 2)
        assert entities == []

    def test_special_characters(self):
        """Test extraction handles special characters."""
        text = "Test@#$%^&*()_+{}|:<>?[]\\;',./"
        entities = extract_entities_from_text(text)
        # Should not crash and should handle gracefully
        assert isinstance(entities, list)

    def test_unicode_text(self):
        """Test extraction from unicode text."""
        text = "Python 中文 测试 🚀"
        entities = extract_entities_from_text(text)
        # Should handle unicode gracefully
        assert isinstance(entities, list)

    def test_very_long_text(self):
        """Test extraction from very long text with proper nouns."""
        text = "John Smith works at Microsoft Research. " * 10000
        entities = extract_entities_from_text(text)
        john_entity = next((e for e in entities if e["name"].lower() == "john smith"), None)
        assert john_entity is not None
        assert john_entity["frequency"] == 10000

        ms_research = next((e for e in entities if e["name"].lower() == "microsoft research"), None)
        assert ms_research is not None
        assert ms_research["frequency"] == 10000


if __name__ == "__main__":
    pytest.main([__file__, "-v"])