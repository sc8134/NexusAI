-- NexusAI Database Initialization Script
-- This runs on first PostgreSQL container startup

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgvector";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- Create custom types
DO $$ BEGIN
    CREATE TYPE user_role AS ENUM ('user', 'admin');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE workspace_role AS ENUM ('owner', 'admin', 'member', 'viewer');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE document_status AS ENUM ('pending', 'processing', 'indexed', 'failed');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE document_type AS ENUM ('pdf', 'docx', 'txt', 'md', 'csv', 'xlsx', 'unknown');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- Grant permissions
GRANT ALL PRIVILEGES ON DATABASE nexus_ai TO postgres;
GRANT ALL ON SCHEMA public TO postgres;

-- Set default search path
ALTER DATABASE nexus_ai SET search_path TO public;