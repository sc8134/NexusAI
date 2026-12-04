"""
Repository Intelligence tables for Phase 4.

Revision ID: 004_repository_intelligence
Revises: 003_fix_embedding_dimension
Create Date: 2024-01-15 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = '004_repository_intelligence'
down_revision = '003_fix_embedding_dimension'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create enum types
    op.execute("CREATE TYPE repository_status AS ENUM ('pending', 'cloning', 'parsing', 'analyzing', 'indexed', 'failed')")
    op.execute("CREATE TYPE repository_type AS ENUM ('local', 'github', 'gitlab', 'bitbucket')")
    op.execute("CREATE TYPE language AS ENUM ('python', 'javascript', 'typescript', 'go', 'rust', 'java', 'cpp', 'csharp', 'ruby', 'php', 'swift', 'kotlin', 'scala', 'other')")
    op.execute("CREATE TYPE symbol_kind AS ENUM ('module', 'class', 'interface', 'function', 'method', 'property', 'variable', 'constant', 'enum', 'struct', 'trait', 'type_alias', 'namespace', 'import', 'export')")
    op.execute("CREATE TYPE reference_kind AS ENUM ('call', 'instantiation', 'inheritance', 'implementation', 'import', 'type_reference', 'decorator', 'assignment', 'access')")
    op.execute("CREATE TYPE documentation_type AS ENUM ('overview', 'architecture', 'api_reference', 'module_guide', 'class_guide', 'function_guide', 'dependency_graph', 'usage_example')")

    # Repositories table
    op.create_table(
        'repositories',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('repository_type', sa.Enum('local', 'github', 'gitlab', 'bitbucket', name='repository_type', create_type=False), nullable=False, server_default='local'),
        sa.Column('source_url', sa.String(1000), nullable=True),
        sa.Column('local_path', sa.String(1000), nullable=True),
        sa.Column('default_branch', sa.String(100), nullable=False, server_default='main'),
        sa.Column('commit_hash', sa.String(64), nullable=True),
        sa.Column('status', sa.Enum('pending', 'cloning', 'parsing', 'analyzing', 'indexed', 'failed', name='repository_status', create_type=False), nullable=False, server_default='pending'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('language_stats', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('file_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_lines', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('indexed_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_repositories_workspace_id', 'repositories', ['workspace_id'])
    op.create_index('ix_repositories_status', 'repositories', ['status'])
    op.create_index('ix_repositories_created_at', 'repositories', ['created_at'])

    # Repository Files table
    op.create_table(
        'repository_files',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('repository_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('repositories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('path', sa.String(1000), nullable=False),
        sa.Column('relative_path', sa.String(1000), nullable=False),
        sa.Column('language', sa.Enum('python', 'javascript', 'typescript', 'go', 'rust', 'java', 'cpp', 'csharp', 'ruby', 'php', 'swift', 'kotlin', 'scala', 'other', name='language', create_type=False), nullable=False, server_default='other'),
        sa.Column('size_bytes', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('line_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('content_hash', sa.String(64), nullable=False),
        sa.Column('is_binary', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('is_generated', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_repository_files_repository_id', 'repository_files', ['repository_id'])
    op.create_index('ix_repository_files_path', 'repository_files', ['path'])
    op.create_index('ix_repository_files_language', 'repository_files', ['language'])

    # Code Symbols table
    op.create_table(
        'code_symbols',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('repository_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('repositories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('file_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('repository_files.id', ondelete='CASCADE'), nullable=False),
        sa.Column('parent_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('code_symbols.id', ondelete='CASCADE'), nullable=True),
        sa.Column('name', sa.String(500), nullable=False),
        sa.Column('qualified_name', sa.String(1000), nullable=False),
        sa.Column('kind', sa.Enum('module', 'class', 'interface', 'function', 'method', 'property', 'variable', 'constant', 'enum', 'struct', 'trait', 'type_alias', 'namespace', 'import', 'export', name='symbol_kind', create_type=False), nullable=False),
        sa.Column('signature', sa.Text(), nullable=True),
        sa.Column('docstring', sa.Text(), nullable=True),
        sa.Column('start_line', sa.Integer(), nullable=False),
        sa.Column('end_line', sa.Integer(), nullable=False),
        sa.Column('start_column', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('end_column', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('visibility', sa.String(50), nullable=True),
        sa.Column('is_async', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('is_static', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('is_abstract', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('decorators', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('type_annotation', sa.String(500), nullable=True),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('embedding', postgresql.VECTOR(768), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_code_symbols_repository_id', 'code_symbols', ['repository_id'])
    op.create_index('ix_code_symbols_file_id', 'code_symbols', ['file_id'])
    op.create_index('ix_code_symbols_name', 'code_symbols', ['name'])
    op.create_index('ix_code_symbols_kind', 'code_symbols', ['kind'])
    op.create_index('ix_code_symbols_parent_id', 'code_symbols', ['parent_id'])
    op.create_index('ix_code_symbols_qualified_name', 'code_symbols', ['qualified_name'])

    # Symbol References table
    op.create_table(
        'symbol_references',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('repository_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('repositories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_symbol_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('code_symbols.id', ondelete='CASCADE'), nullable=False),
        sa.Column('target_symbol_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('code_symbols.id', ondelete='SET NULL'), nullable=True),
        sa.Column('target_name', sa.String(500), nullable=False),
        sa.Column('target_qualified_name', sa.String(1000), nullable=True),
        sa.Column('kind', sa.Enum('call', 'instantiation', 'inheritance', 'implementation', 'import', 'type_reference', 'decorator', 'assignment', 'access', name='reference_kind', create_type=False), nullable=False),
        sa.Column('file_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('repository_files.id', ondelete='CASCADE'), nullable=False),
        sa.Column('line', sa.Integer(), nullable=False),
        sa.Column('column', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('context', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_symbol_references_source_id', 'symbol_references', ['source_symbol_id'])
    op.create_index('ix_symbol_references_target_id', 'symbol_references', ['target_symbol_id'])
    op.create_index('ix_symbol_references_kind', 'symbol_references', ['kind'])

    # Repository Documentation table
    op.create_table(
        'repository_documentation',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('repository_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('repositories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('doc_type', sa.Enum('overview', 'architecture', 'api_reference', 'module_guide', 'class_guide', 'function_guide', 'dependency_graph', 'usage_example', name='documentation_type', create_type=False), nullable=False),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('format', sa.String(50), nullable=False, server_default='markdown'),
        sa.Column('target_symbols', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_repository_documentation_repository_id', 'repository_documentation', ['repository_id'])
    op.create_index('ix_repository_documentation_type', 'repository_documentation', ['doc_type'])

    # Architecture Nodes table
    op.create_table(
        'architecture_nodes',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('repository_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('repositories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(500), nullable=False),
        sa.Column('qualified_name', sa.String(1000), nullable=False),
        sa.Column('kind', sa.String(100), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('file_ids', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('symbol_ids', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('x', sa.Float(), nullable=True),
        sa.Column('y', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_architecture_nodes_repository_id', 'architecture_nodes', ['repository_id'])
    op.create_index('ix_architecture_nodes_kind', 'architecture_nodes', ['kind'])

    # Architecture Edges table
    op.create_table(
        'architecture_edges',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('repository_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('repositories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('architecture_nodes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('target_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('architecture_nodes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(100), nullable=False),
        sa.Column('weight', sa.Float(), nullable=False, server_default='1.0'),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_architecture_edges_repository_id', 'architecture_edges', ['repository_id'])
    op.create_index('ix_architecture_edges_source', 'architecture_edges', ['source_id'])
    op.create_index('ix_architecture_edges_target', 'architecture_edges', ['target_id'])
    op.create_index('ix_architecture_edges_kind', 'architecture_edges', ['kind'])


def downgrade() -> None:
    # Drop tables in reverse order
    op.drop_table('architecture_edges')
    op.drop_table('architecture_nodes')
    op.drop_table('repository_documentation')
    op.drop_table('symbol_references')
    op.drop_table('code_symbols')
    op.drop_table('repository_files')
    op.drop_table('repositories')

    # Drop enum types
    op.execute('DROP TYPE IF EXISTS documentation_type')
    op.execute('DROP TYPE IF EXISTS reference_kind')
    op.execute('DROP TYPE IF EXISTS symbol_kind')
    op.execute('DROP TYPE IF EXISTS language')
    op.execute('DROP TYPE IF EXISTS repository_type')
    op.execute('DROP TYPE IF EXISTS repository_status')