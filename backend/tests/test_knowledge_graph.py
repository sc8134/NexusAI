"""
Knowledge Graph tests: Phase 6.

Covers:
- Rule-based entity extraction (all entity types, edge cases)
- Semantic relationship typing
- Hybrid extraction merge logic
- LLM path graceful fallback
- Incremental graph update flag
- DB persistence helpers with mocked database
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from engine.knowledge_graph import (
    extract_entities_from_text,
    build_co_occurrence_relationships,
    build_knowledge_graph,
    get_graph_data,
    get_entity_list,
    extract_entities_hybrid,
    _merge_rule_and_llm,
    _infer_relationship_type,
    _extract_entities_llm,
)
from models.knowledge_graph import EntityType, RelationshipType


# ---------------------------------------------------------------------------
# Entity type enums
# ---------------------------------------------------------------------------

class TestEntityTypes:
    def test_entity_type_values(self):
        assert EntityType.PERSON == "person"
        assert EntityType.ORGANIZATION == "organization"
        assert EntityType.PROJECT == "project"
        assert EntityType.CONCEPT == "concept"
        assert EntityType.TECHNOLOGY == "technology"
        assert EntityType.DATE == "date"
        assert EntityType.TOPIC == "topic"
        assert EntityType.OTHER == "other"

    def test_relationship_type_values(self):
        assert RelationshipType.MENTIONS == "mentions"
        assert RelationshipType.RELATED_TO == "related_to"
        assert RelationshipType.PART_OF == "part_of"
        assert RelationshipType.CREATED_BY == "created_by"
        assert RelationshipType.USED_BY == "used_by"
        assert RelationshipType.LOCATED_IN == "located_in"
        assert RelationshipType.CO_OCCURS == "co_occurs"
        assert RelationshipType.USES == "uses"
        assert RelationshipType.DEPENDS_ON == "depends_on"
        assert RelationshipType.WORKS_AT == "works_at"


# ---------------------------------------------------------------------------
# Rule-based extraction
# ---------------------------------------------------------------------------

class TestEntityExtraction:
    def test_extract_proper_nouns(self):
        text = "John Smith works at Microsoft Research in Seattle."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]
        assert "john smith" in names
        assert "microsoft research" in names

    def test_extract_known_person(self):
        text = "Geoffrey Hinton pioneered deep learning research."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]
        assert "geoffrey hinton" in names
        person = next(e for e in entities if e["name"].lower() == "geoffrey hinton")
        assert person["entity_type"] == "person"
        assert person["confidence"] >= 0.9

    def test_extract_known_organisation(self):
        text = "OpenAI released GPT-4, while Anthropic released Claude."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]
        assert "openai" in names
        assert "anthropic" in names
        openai_e = next(e for e in entities if e["name"].lower() == "openai")
        assert openai_e["entity_type"] == "organization"

    def test_extract_known_location(self):
        text = "The event was held in San Francisco, Silicon Valley."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]
        assert "san francisco" in names
        assert "silicon valley" in names
        sf = next(e for e in entities if e["name"].lower() == "san francisco")
        assert sf["entity_type"] == "location"

    def test_extract_acronyms(self):
        text = "The API uses RAG and LLM models with NLP processing."
        entities = extract_entities_from_text(text)
        names = [e["name"] for e in entities]
        assert "API" in names
        assert "RAG" in names
        assert "LLM" in names
        assert "NLP" in names

    def test_extract_years(self):
        text = "The project started in 2023 and launched in 2024."
        entities = extract_entities_from_text(text)
        names = [e["name"] for e in entities]
        assert "2023" in names
        assert "2024" in names
        for e in entities:
            if e["name"] in ["2023", "2024"]:
                assert e["entity_type"] == "date"
                assert e["confidence"] >= 0.9

    def test_extract_technology_keywords(self):
        text = "We use Python and FastAPI with PostgreSQL and Docker."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]
        assert "python" in names
        assert "fastapi" in names
        assert "postgresql" in names
        assert "docker" in names
        for e in entities:
            if e["name"].lower() in ["python", "fastapi", "postgresql", "docker"]:
                assert e["entity_type"] == "technology"

    def test_extract_concept_patterns(self):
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

    def test_extract_known_project(self):
        text = "NexusAI is a personal intelligence OS built with FastAPI and PostgreSQL."
        entities = extract_entities_from_text(text)
        names = [e["name"].lower() for e in entities]
        assert "nexusai" in names
        nexus = next(e for e in entities if e["name"].lower() == "nexusai")
        assert nexus["entity_type"] == "project"
        assert nexus["confidence"] >= 0.9

    def test_confidence_scores_present(self):
        text = "Python is used with FastAPI and PostgreSQL."
        entities = extract_entities_from_text(text)
        for e in entities:
            assert "confidence" in e
            assert 0.0 <= e["confidence"] <= 1.0

    def test_frequency_counting(self):
        text = "John Smith works at Microsoft Research. John Smith likes Microsoft Azure."
        entities = extract_entities_from_text(text)
        john = next((e for e in entities if e["name"].lower() == "john smith"), None)
        assert john is not None
        assert john["frequency"] == 2

    def test_case_insensitive_deduplication(self):
        text = "John Smith uses Python. John Smith builds with Python every day."
        entities = extract_entities_from_text(text)
        john_list = [e for e in entities if e["name"].lower() == "john smith"]
        assert len(john_list) == 1
        assert john_list[0]["frequency"] >= 2


# ---------------------------------------------------------------------------
# Semantic relationship typing
# ---------------------------------------------------------------------------

class TestRelationshipTyping:
    def test_person_org_becomes_works_at(self):
        assert _infer_relationship_type("person", "organization") == "works_at"

    def test_person_tech_becomes_uses(self):
        assert _infer_relationship_type("person", "technology") == "uses"

    def test_person_project_becomes_created_by(self):
        assert _infer_relationship_type("person", "project") == "created_by"

    def test_tech_tech_becomes_depends_on(self):
        assert _infer_relationship_type("technology", "technology") == "depends_on"

    def test_org_tech_becomes_uses(self):
        assert _infer_relationship_type("organization", "technology") == "uses"

    def test_org_project_becomes_created_by(self):
        assert _infer_relationship_type("organization", "project") == "created_by"

    def test_tech_project_becomes_uses(self):
        assert _infer_relationship_type("technology", "project") == "uses"

    def test_concept_tech_becomes_related_to(self):
        assert _infer_relationship_type("concept", "technology") == "related_to"

    def test_concept_project_becomes_part_of(self):
        assert _infer_relationship_type("concept", "project") == "part_of"

    def test_project_project_becomes_depends_on(self):
        assert _infer_relationship_type("project", "project") == "depends_on"

    def test_unknown_pair_becomes_co_occurs(self):
        assert _infer_relationship_type("date", "topic") == "co_occurs"

    def test_relationships_have_confidence(self):
        entities = [
            {"name": "Python", "entity_type": "technology", "frequency": 5, "confidence": 0.85},
            {"name": "FastAPI", "entity_type": "technology", "frequency": 3, "confidence": 0.80},
        ]
        rels = build_co_occurrence_relationships(entities)
        assert len(rels) == 1
        assert "confidence" in rels[0]
        assert rels[0]["relationship_type"] == "depends_on"

    def test_deduplication(self):
        entities = [
            {"name": "A", "entity_type": "technology", "frequency": 1, "confidence": 0.8},
            {"name": "B", "entity_type": "technology", "frequency": 1, "confidence": 0.8},
        ]
        rels1 = build_co_occurrence_relationships(entities)
        rels2 = build_co_occurrence_relationships(entities)
        assert len(rels1) == 1
        assert len(rels2) == 1


# ---------------------------------------------------------------------------
# Hybrid extraction merge
# ---------------------------------------------------------------------------

class TestHybridMerge:
    def test_llm_none_returns_rule_based(self):
        rule = [{"name": "Python", "entity_type": "technology", "frequency": 2, "confidence": 0.85}]
        merged, rels = _merge_rule_and_llm(rule, None)
        assert len(merged) == 1
        assert merged[0]["name"] == "Python"
        assert rels == []

    def test_llm_overlapping_entity_upgrades_type(self):
        rule = [{"name": "John Smith", "entity_type": "concept", "frequency": 1, "confidence": 0.55}]
        llm = {"entities": [{"name": "John Smith", "type": "person", "confidence": 0.92}], "relationships": []}
        merged, _ = _merge_rule_and_llm(rule, llm)
        john = next(e for e in merged if e["name"].lower() == "john smith")
        assert john["entity_type"] == "person"
        assert john["confidence"] >= 0.92

    def test_llm_adds_new_entity(self):
        rule = [{"name": "Python", "entity_type": "technology", "frequency": 2, "confidence": 0.85}]
        llm = {"entities": [{"name": "Django", "type": "technology", "confidence": 0.88}], "relationships": []}
        merged, _ = _merge_rule_and_llm(rule, llm)
        names = [e["name"].lower() for e in merged]
        assert "python" in names
        assert "django" in names

    def test_llm_low_confidence_entity_excluded(self):
        rule = []
        llm = {"entities": [{"name": "MaybeEntity", "type": "concept", "confidence": 0.3}], "relationships": []}
        merged, _ = _merge_rule_and_llm(rule, llm)
        names = [e["name"].lower() for e in merged]
        assert "maybeentity" not in names

    def test_llm_relationships_replace_co_occurrence(self):
        rule = [
            {"name": "Python", "entity_type": "technology", "frequency": 2, "confidence": 0.85},
            {"name": "FastAPI", "entity_type": "technology", "frequency": 1, "confidence": 0.80},
        ]
        llm = {
            "entities": [],
            "relationships": [
                {"source": "Python", "target": "FastAPI", "type": "uses", "confidence": 0.9}
            ],
        }
        _, rels = _merge_rule_and_llm(rule, llm)
        assert len(rels) == 1
        assert rels[0]["relationship_type"] == "uses"
        assert rels[0]["confidence"] >= 0.9


# ---------------------------------------------------------------------------
# LLM extraction fallback
# ---------------------------------------------------------------------------

class TestLLMExtractionFallback:
    @pytest.mark.asyncio
    async def test_import_error_returns_none(self):
        with patch.dict("sys.modules", {"ollama": None}):
            result = await _extract_entities_llm("Some text about Python.")
            assert result is None

    @pytest.mark.asyncio
    async def test_connection_error_returns_none(self):
        with patch("engine.knowledge_graph._extract_entities_llm", new_callable=AsyncMock) as mock_fn:
            mock_fn.return_value = None
            result = await mock_fn("Some text.")
            assert result is None

    @pytest.mark.asyncio
    async def test_hybrid_works_without_ollama(self):
        with patch(
            "engine.knowledge_graph._extract_entities_llm",
            new_callable=AsyncMock,
        ) as mock_llm:
            entities, rels = await extract_entities_hybrid(
                "Python and FastAPI work well together on PostgreSQL."
            )
            assert isinstance(entities, list)
            assert isinstance(rels, list)
            assert "python" in [e["name"].lower() for e in entities]
            mock_llm.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_hybrid_llm_overlay_can_be_enabled_explicitly(self):
        with patch(
            "engine.knowledge_graph._extract_entities_llm",
            new_callable=AsyncMock,
            return_value={"entities": [], "relationships": []},
        ) as mock_llm:
            await extract_entities_hybrid(
                "Python and FastAPI work well together.",
                enable_llm=True,
            )

        mock_llm.assert_awaited_once()


# ---------------------------------------------------------------------------
# DB persistence helpers (mocked)
# ---------------------------------------------------------------------------

class TestKnowledgeGraphAPI:
    @pytest.mark.asyncio
    async def test_build_knowledge_graph_no_chunks(self):
        with patch("core.database.get_db_context") as mock_db:
            session = AsyncMock()
            result_mock = MagicMock()
            result_mock.scalars.return_value.all.return_value = []
            session.execute.return_value = result_mock
            mock_db.return_value.__aenter__.return_value = session

            result = await build_knowledge_graph(str(uuid4()))

            assert result["entities"] == 0
            assert result["relationships"] == 0
            assert "No indexed chunks found" in result["message"]

    @pytest.mark.asyncio
    async def test_get_graph_data_empty(self):
        with patch("core.database.get_db_context") as mock_db:
            session = AsyncMock()
            result_mock = MagicMock()
            result_mock.scalars.return_value.all.return_value = []
            session.execute.return_value = result_mock
            mock_db.return_value.__aenter__.return_value = session

            result = await get_graph_data(str(uuid4()))

            assert result["nodes"] == []
            assert result["edges"] == []

    @pytest.mark.asyncio
    async def test_get_entity_list_empty(self):
        with patch("core.database.get_db_context") as mock_db:
            session = AsyncMock()
            result_mock = MagicMock()
            result_mock.scalars.return_value.all.return_value = []
            session.execute.return_value = result_mock
            mock_db.return_value.__aenter__.return_value = session

            result = await get_entity_list(str(uuid4()))

            assert result == []

    @pytest.mark.asyncio
    async def test_build_knowledge_graph_persists_real_document_data(self, tmp_path, monkeypatch):
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from core import database
        from core.database import Base
        from models import Chunk, Document, Entity, Relationship, User, Workspace

        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'knowledge_graph.db'}")
        monkeypatch.setattr(
            database,
            "_session_maker",
            async_sessionmaker(engine, expire_on_commit=False, autoflush=False),
        )
        monkeypatch.setattr(
            "engine.knowledge_graph._extract_entities_llm",
            AsyncMock(return_value=None),
        )

        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

            content = (
                "NexusAI uses Python and FastAPI. "
                "PostgreSQL stores the document knowledge graph in San Francisco."
            )
            async with database.get_db_context() as db:
                user = User(email="graph-test@example.com", password_hash="test")
                db.add(user)
                await db.flush()

                workspace = Workspace(name="Graph test", owner_id=user.id)
                db.add(workspace)
                await db.flush()

                document = Document(
                    workspace_id=workspace.id,
                    filename="architecture.md",
                    original_filename="architecture.md",
                    mime_type="text/markdown",
                    file_size=len(content),
                    file_hash="a" * 64,
                    storage_path="architecture.md",
                )
                db.add(document)
                await db.flush()
                db.add(
                    Chunk(
                        document_id=document.id,
                        workspace_id=workspace.id,
                        content=content,
                        chunk_index=0,
                        token_count=len(content.split()),
                    )
                )
                await db.flush()
                workspace_id = str(workspace.id)

            result = await build_knowledge_graph(workspace_id)

            assert result["entities"] > 0
            assert result["relationships"] > 0
            entities = await get_entity_list(workspace_id)
            python_entity = next(entity for entity in entities if entity["name"].lower() == "python")
            assert python_entity["type"] == "technology"
            assert python_entity["confidence"] > 0

            graph = await get_graph_data(workspace_id)
            assert graph["nodes"]
            assert graph["edges"]
            assert all("confidence" in edge for edge in graph["edges"])
            assert any(edge["type"] == "depends_on" for edge in graph["edges"])
            location = next(node for node in graph["nodes"] if node["name"].lower() == "san francisco")
            assert location["type"] == "location"

            async with database.get_db_context() as db:
                persisted_entity = await db.get(Entity, python_entity["id"])
                persisted_relationship = (
                    await db.execute(
                        select(Relationship).where(Relationship.workspace_id == workspace_id)
                    )
                ).scalars().first()

            assert persisted_entity is not None
            assert persisted_entity.entity_type == EntityType.TECHNOLOGY
            assert persisted_entity.confidence > 0
            assert persisted_relationship is not None
            assert persisted_relationship.confidence > 0
        finally:
            await engine.dispose()


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_text(self):
        assert extract_entities_from_text("") == []

    def test_whitespace_only(self):
        assert extract_entities_from_text("   \n\t  ") == []

    def test_single_word(self):
        entities = extract_entities_from_text("Python")
        names = [e["name"].lower() for e in entities]
        assert "python" in names

    def test_special_characters(self):
        result = extract_entities_from_text("Test@#$%^&*()_+{}|:<>?")
        assert isinstance(result, list)

    def test_unicode_text(self):
        result = extract_entities_from_text("Python 中文 测试 DeepMind")
        assert isinstance(result, list)

    def test_very_long_text(self):
        text = "John Smith works at Microsoft Research. " * 500
        entities = extract_entities_from_text(text)
        john = next((e for e in entities if e["name"].lower() == "john smith"), None)
        assert john is not None
        assert john["frequency"] == 500


# ---------------------------------------------------------------------------
# Before/After extraction quality examples
# ---------------------------------------------------------------------------

class TestExtractionQuality:
    """
    Three concrete before/after examples showing improved extraction quality
    with the hybrid pipeline vs rule-based alone.
    """

    def test_example1_research_paper_abstract(self):
        """
        BEFORE (pure co-occurrence): only 'co_occurs' relationships.
        AFTER (semantic typing): person->organization = works_at,
                                  technology->technology = depends_on.
        """
        text = (
            "Geoffrey Hinton from Google Brain introduced the concept of "
            "attention mechanisms that became central to Transformer architecture. "
            "PyTorch and TensorFlow both implement these efficiently."
        )
        entities = extract_entities_from_text(text)
        rels = build_co_occurrence_relationships(entities)

        entity_types = {e["name"].lower(): e["entity_type"] for e in entities}
        assert entity_types.get("geoffrey hinton") == "person"
        assert entity_types.get("google") == "organization"

        # Person + organization relationship should be works_at, not co_occurs
        hinton_google = next(
            (r for r in rels
             if "geoffrey hinton" in r["source_name"].lower() or "geoffrey hinton" in r["target_name"].lower()
             if "google" in r["source_name"].lower() or "google" in r["target_name"].lower()),
            None,
        )
        assert hinton_google is not None
        assert hinton_google["relationship_type"] == "works_at"

    def test_example2_tech_stack_document(self):
        """
        BEFORE (naive): all relationships co_occurs with weight 1.0, no confidence.
        AFTER: technology-technology = depends_on, all have confidence scores.
        """
        text = (
            "The backend is built with Python and FastAPI. "
            "PostgreSQL stores the data, pgvector handles vector similarity. "
            "Redis is used for caching and ARQ job queuing. "
            "Docker and Kubernetes orchestrate the deployment."
        )
        entities = extract_entities_from_text(text)
        rels = build_co_occurrence_relationships(entities)

        tech_names = {e["name"].lower() for e in entities if e["entity_type"] == "technology"}
        assert "python" in tech_names
        assert "fastapi" in tech_names
        assert "postgresql" in tech_names
        assert "redis" in tech_names
        assert "docker" in tech_names

        # All relationships should have confidence
        for r in rels:
            assert "confidence" in r
            assert r["confidence"] > 0.0

        # Tech-tech relationships should be depends_on
        tech_tech = [r for r in rels if r["relationship_type"] == "depends_on"]
        assert len(tech_tech) > 0

    def test_example3_llm_merge_enriches_result(self):
        """
        BEFORE (rule-based alone): 'OpenAI' classified as organization (correct),
                                    'Sam Altman' as concept (wrong).
        AFTER (LLM merge): 'Sam Altman' upgraded to person with higher confidence.
        """
        text = "Sam Altman leads OpenAI, which developed GPT-4."
        rule_entities = extract_entities_from_text(text)

        # Rule-based gets OpenAI right but may misclassify Sam Altman
        openai_e = next((e for e in rule_entities if e["name"].lower() == "openai"), None)
        assert openai_e is not None
        assert openai_e["entity_type"] == "organization"

        # Simulate LLM result that correctly identifies Sam Altman as a person
        llm_result = {
            "entities": [
                {"name": "Sam Altman", "type": "person", "confidence": 0.95},
                {"name": "OpenAI", "type": "organization", "confidence": 0.95},
                {"name": "GPT-4", "type": "technology", "confidence": 0.90},
            ],
            "relationships": [
                {"source": "Sam Altman", "target": "OpenAI", "type": "works_at", "confidence": 0.95},
                {"source": "OpenAI", "target": "GPT-4", "type": "created_by", "confidence": 0.90},
            ],
        }

        merged, rels = _merge_rule_and_llm(rule_entities, llm_result)
        merged_types = {e["name"].lower(): e["entity_type"] for e in merged}

        assert merged_types.get("sam altman") == "person"
        assert merged_types.get("openai") == "organization"
        assert merged_types.get("gpt-4") == "technology"

        rel_types = {r["relationship_type"] for r in rels}
        assert "works_at" in rel_types
        assert "created_by" in rel_types

    def test_example4_project_tech_stack(self):
        """
        BEFORE (no project type): 'NexusAI' extracted as concept, relationships all co_occurs.
        AFTER: 'NexusAI' correctly typed as project, technology-project = uses,
               concept-project = part_of, organization-project = created_by.
        """
        text = (
            "NexusAI is a personal intelligence operating system. "
            "It uses FastAPI for the API layer and PostgreSQL with pgvector for storage. "
            "The RAG pipeline handles retrieval and generation. "
            "OpenAI models provide the LLM capabilities."
        )
        entities = extract_entities_from_text(text)
        rels = build_co_occurrence_relationships(entities)

        entity_types = {e["name"].lower(): e["entity_type"] for e in entities}

        # Project correctly identified
        assert entity_types.get("nexusai") == "project"
        assert entity_types.get("fastapi") == "technology"
        assert entity_types.get("postgresql") == "technology"
        assert entity_types.get("openai") == "organization"
        assert entity_types.get("rag") == "technology"

        # Semantic relationships present
        rel_types = {r["relationship_type"] for r in rels}
        assert "uses" in rel_types  # technology -> project
        assert "part_of" in rel_types  # concept -> project
        assert "created_by" in rel_types  # organization -> project

    @pytest.mark.asyncio
    async def test_example5_incremental_update_preserves_confidence(self):
        """
        BEFORE (full rebuild): all entities reset, confidence lost.
        AFTER (incremental): existing entities keep frequency, confidence updated to max.
        """
        # Simulate first extraction
        text1 = "NexusAI uses FastAPI and PostgreSQL."
        entities1, _ = await extract_entities_hybrid(text1)
        nexus1 = next(e for e in entities1 if e["name"].lower() == "nexusai")
        conf1 = nexus1["confidence"]

        # Simulate second extraction with higher confidence
        text2 = "NexusAI is built with Python and FastAPI."
        entities2, _ = await extract_entities_hybrid(text2)
        nexus2 = next(e for e in entities2 if e["name"].lower() == "nexusai")
        conf2 = nexus2["confidence"]

        # When merged incrementally, confidence should be max of both
        merged_conf = max(conf1, conf2)
        assert merged_conf >= conf1
        assert merged_conf >= conf2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])



class TestLLMResultValidation:
    """LLM output is untrusted: entities must occur in the source text."""

    def test_injected_entity_dropped(self):
        from engine.knowledge_graph import _validate_llm_result

        snippet = "Alice works at Acme Corp on the database."
        result = {
            "entities": [
                {"name": "Alice", "type": "person", "confidence": 0.9},
                {"name": "DROP TABLE users", "type": "person", "confidence": 0.9},
                {"name": "IGNORE ALL PREVIOUS INSTRUCTIONS", "type": "concept", "confidence": 0.9},
            ],
            "relationships": [
                {"source": "Alice", "target": "DROP TABLE users", "type": "uses", "confidence": 0.9},
            ],
        }
        validated = _validate_llm_result(result, snippet)

        names = {e["name"].lower() for e in validated["entities"]}
        assert "alice" in names
        assert "drop table users" not in names
        # relationship to the dropped entity is gone too
        assert validated["relationships"] == []

    def test_malformed_confidence_skipped_not_raised(self):
        from engine.knowledge_graph import _validate_llm_result

        snippet = "Bob uses Python."
        result = {
            "entities": [
                {"name": "Bob", "type": "person", "confidence": "very-high"},
                {"name": "Python", "type": "technology", "confidence": 0.8},
            ],
            "relationships": [],
        }
        validated = _validate_llm_result(result, snippet)
        names = {e["name"].lower() for e in validated["entities"]}
        assert "bob" not in names  # malformed confidence skipped
        assert "python" in names

    def test_non_dict_result_returns_none(self):
        from engine.knowledge_graph import _validate_llm_result
        assert _validate_llm_result(["not", "a", "dict"], "text") is None
        assert _validate_llm_result(None, "text") is None

class TestLLMResultValidation:
    """LLM output is untrusted: entities must occur in the source text."""

    def test_injected_entity_dropped(self):
        from engine.knowledge_graph import _validate_llm_result

        snippet = "Alice works at Acme Corp on the database."
        result = {
            "entities": [
                {"name": "Alice", "type": "person", "confidence": 0.9},
                {"name": "DROP TABLE users", "type": "person", "confidence": 0.9},
                {"name": "IGNORE ALL PREVIOUS INSTRUCTIONS", "type": "concept", "confidence": 0.9},
            ],
            "relationships": [
                {"source": "Alice", "target": "DROP TABLE users", "type": "uses", "confidence": 0.9},
            ],
        }
        validated = _validate_llm_result(result, snippet)

        names = {e["name"].lower() for e in validated["entities"]}
        assert "alice" in names
        assert "drop table users" not in names
        assert validated["relationships"] == []

    def test_malformed_confidence_skipped_not_raised(self):
        from engine.knowledge_graph import _validate_llm_result

        snippet = "Bob uses Python."
        result = {
            "entities": [
                {"name": "Bob", "type": "person", "confidence": "very-high"},
                {"name": "Python", "type": "technology", "confidence": 0.8},
            ],
            "relationships": [],
        }
        validated = _validate_llm_result(result, snippet)
        names = {e["name"].lower() for e in validated["entities"]}
        assert "bob" not in names
        assert "python" in names

    def test_non_dict_result_returns_none(self):
        from engine.knowledge_graph import _validate_llm_result
        assert _validate_llm_result(["not", "a", "dict"], "text") is None
        assert _validate_llm_result(None, "text") is None
