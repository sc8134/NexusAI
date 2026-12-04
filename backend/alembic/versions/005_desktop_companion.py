"""
Desktop Companion tables for Phase 5.

Revision ID: 005_desktop_companion
Revises: 004_repository_intelligence
Create Date: 2024-01-15 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = '005_desktop_companion'
down_revision = '004_repository_intelligence'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create enum types
    op.execute("CREATE TYPE desktop_client_status AS ENUM ('online', 'offline', 'syncing', 'error')")
    op.execute("CREATE TYPE sync_status AS ENUM ('pending', 'syncing', 'synced', 'conflict', 'error', 'ignored')")
    op.execute("CREATE TYPE watch_event_type AS ENUM ('created', 'modified', 'deleted', 'moved')")

    # Desktop Clients table
    op.create_table(
        'desktop_clients',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('platform', sa.String(50), nullable=False),
        sa.Column('platform_version', sa.String(50), nullable=True),
        sa.Column('client_version', sa.String(50), nullable=False),
        sa.Column('status', sa.Enum('online', 'offline', 'syncing', 'error', name='desktop_client_status', create_type=False), nullable=False, server_default='offline'),
        sa.Column('last_seen', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync', sa.DateTime(timezone=True), nullable=True),
        sa.Column('config', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_desktop_clients_user_id', 'desktop_clients', ['user_id'])
    op.create_index('ix_desktop_clients_status', 'desktop_clients', ['status'])
    op.create_index('ix_desktop_clients_last_seen', 'desktop_clients', ['last_seen'])

    # Watched Folders table
    op.create_table(
        'watched_folders',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('client_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('desktop_clients.id', ondelete='CASCADE'), nullable=False),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('workspaces.id', ondelete='SET NULL'), nullable=True),
        sa.Column('path', sa.String(1000), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('recursive', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('include_patterns', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('exclude_patterns', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('max_file_size', sa.BigInteger(), nullable=False, server_default='104857600'),  # 100MB
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('last_scan', sa.DateTime(timezone=True), nullable=True),
        sa.Column('file_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_size', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('config', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_watched_folders_client_id', 'watched_folders', ['client_id'])
    op.create_index('ix_watched_folders_workspace_id', 'watched_folders', ['workspace_id'])
    op.create_index('ix_watched_folders_path', 'watched_folders', ['path'])

    # Sync Items table
    op.create_table(
        'sync_items',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('client_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('desktop_clients.id', ondelete='CASCADE'), nullable=False),
        sa.Column('watched_folder_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('watched_folders.id', ondelete='SET NULL'), nullable=True),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('workspaces.id', ondelete='SET NULL'), nullable=True),
        sa.Column('local_path', sa.String(1000), nullable=False),
        sa.Column('relative_path', sa.String(1000), nullable=False),
        sa.Column('remote_path', sa.String(1000), nullable=True),
        sa.Column('status', sa.Enum('pending', 'syncing', 'synced', 'conflict', 'error', 'ignored', name='sync_status', create_type=False), nullable=False, server_default='pending'),
        sa.Column('content_hash', sa.String(64), nullable=True),
        sa.Column('size', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('mime_type', sa.String(100), nullable=True),
        sa.Column('last_modified_local', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_modified_remote', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_attempt', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('retry_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_sync_items_client_id', 'sync_items', ['client_id'])
    op.create_index('ix_sync_items_watched_folder_id', 'sync_items', ['watched_folder_id'])
    op.create_index('ix_sync_items_status', 'sync_items', ['status'])
    op.create_index('ix_sync_items_local_path', 'sync_items', ['local_path'])
    op.create_index('ix_sync_items_remote_path', 'sync_items', ['remote_path'])
    op.create_index('ix_sync_items_content_hash', 'sync_items', ['content_hash'])

    # Watch Events table
    op.create_table(
        'watch_events',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('uuid_generate_v4()')),
        sa.Column('client_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('desktop_clients.id', ondelete='CASCADE'), nullable=False),
        sa.Column('watched_folder_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('watched_folders.id', ondelete='SET NULL'), nullable=True),
        sa.Column('event_type', sa.Enum('created', 'modified', 'deleted', 'moved', name='watch_event_type', create_type=False), nullable=False),
        sa.Column('path', sa.String(1000), nullable=False),
        sa.Column('old_path', sa.String(1000), nullable=True),
        sa.Column('is_directory', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('size', sa.BigInteger(), nullable=True),
        sa.Column('metadata', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_watch_events_client_id', 'watch_events', ['client_id'])
    op.create_index('ix_watch_events_watched_folder_id', 'watch_events', ['watched_folder_id'])
    op.create_index('ix_watch_events_event_type', 'watch_events', ['event_type'])
    op.create_index('ix_watch_events_created_at', 'watch_events', ['created_at'])
    op.create_index('ix_watch_events_path', 'watch_events', ['path'])


def downgrade() -> None:
    # Drop tables in reverse order
    op.drop_table('watch_events')
    op.drop_table('sync_items')
    op.drop_table('watched_folders')
    op.drop_table('desktop_clients')

    # Drop enum types
    op.execute('DROP TYPE IF EXISTS watch_event_type')
    op.execute('DROP TYPE IF EXISTS sync_status')
    op.execute('DROP TYPE IF EXISTS desktop_client_status')