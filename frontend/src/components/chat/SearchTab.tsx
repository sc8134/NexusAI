"use client"

import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { searchApi } from '../../services/api'
import { Button } from '../ui/Button'
import { Input } from '../ui/Input'
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../ui/Card'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '../ui/Tabs'
import { LoadingSpinner } from '../ui/LoadingSpinner'
import { FileText, Search, X, Filter, ChevronDown, ChevronUp } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'

interface SearchResult {
  chunk_id: string
  document_id: string
  document_filename: string
  content: string
  chunk_index: number
  token_count: number
  score: number
  search_type: string
  rank: number
  metadata: Record<string, unknown>
}

interface SearchResponse {
  results: SearchResult[]
  total_found: number
  query: string
  search_type: string
  latency_ms: number
  embedding_latency_ms: number
}

interface Document {
  id: string
  workspace_id: string
  filename: string
  original_filename: string
  file_type: string
  mime_type: string
  file_size: number
  file_hash: string
  status: 'pending' | 'processing' | 'indexed' | 'failed'
  error_message: string | null
  metadata: Record<string, unknown>
  chunk_count: number
  created_at: string
  updated_at: string
  processed_at: string | null
}

interface SearchTabProps {
  workspaceId: string
}

export function SearchTab({ workspaceId }: SearchTabProps) {
  const [query, setQuery] = useState('')
  const [searchType, setSearchType] = useState<'semantic' | 'keyword' | 'hybrid'>('hybrid')
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([])
  const [showFilters, setShowFilters] = useState(false)
  const queryClient = useQueryClient()

  // Fetch documents for filter
  const { data: documentsData } = useQuery({
    queryKey: ['documents', workspaceId],
    queryFn: () => searchApi.list(workspaceId),
    staleTime: 30000,
  })

  const documents = documentsData?.data?.documents?.filter((d: Document) => d.status === 'indexed') || []

  // Search mutation
  const searchMutation = useMutation({
    mutationFn: (data: {
      query: string
      workspace_id: string
      search_type: string
      limit: number
      document_ids?: string[]
    }) => searchApi.search(data),
  })

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    if (!query.trim()) return
    
    searchMutation.mutate({
      query: query.trim(),
      workspace_id: workspaceId,
      search_type: searchType,
      limit: 20,
      document_ids: selectedDocumentIds.length > 0 ? selectedDocumentIds : undefined,
    })
  }

  const handleDocumentFilter = (docId: string) => {
    setSelectedDocumentIds(prev => 
      prev.includes(docId) 
        ? prev.filter(id => id !== docId)
        : [...prev, docId]
    )
  }

  const results: SearchResponse | undefined = searchMutation.data?.data

  return (
    <div className="space-y-4">
      {/* Search Bar */}
      <Card>
        <CardContent className="p-4 pt-6">
          <form onSubmit={handleSearch} className="space-y-4">
            <div className="flex gap-2">
              <div className="relative flex-1">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search your documents..."
                  className="pl-10"
                />
              </div>
              <Button type="submit" disabled={!query.trim() || searchMutation.isPending} loading={searchMutation.isPending}>
                Search
              </Button>
            </div>

            {/* Filters */}
            <div className="flex items-center gap-4 flex-wrap">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setShowFilters(!showFilters)}
                className="gap-1"
              >
                <Filter className="h-4 w-4" />
                Filters
                {showFilters ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
              </Button>

              <div className="flex items-center gap-2">
                <span className="text-sm text-muted-foreground">Type:</span>
                <select
                  value={searchType}
                  onChange={(e) => setSearchType(e.target.value as any)}
                  className="px-2 py-1 border border-input rounded text-sm bg-background"
                >
                  <option value="hybrid">Hybrid (Nexus native + optional vectors)</option>
                  <option value="semantic">Semantic (falls back to native if disabled)</option>
                  <option value="keyword">Keyword</option>
                </select>
              </div>

              {selectedDocumentIds.length > 0 && (
                <div className="flex items-center gap-2">
                  <span className="text-sm text-muted-foreground">
                    {selectedDocumentIds.length} document(s) selected
                  </span>
                  <Button variant="ghost" size="sm" onClick={() => setSelectedDocumentIds([])}>
                    <X className="h-3 w-3 mr-1" />
                    Clear
                  </Button>
                </div>
              )}
            </div>

            {/* Document filter dropdown */}
            {showFilters && documents.length > 0 && (
              <div className="border border-border rounded-lg p-3 space-y-2 max-h-60 overflow-y-auto">
                <p className="text-sm font-medium">Filter by documents</p>
                {documents.map((doc: Document) => (
                  <label key={doc.id} className="flex items-center gap-2 cursor-pointer text-sm">
                    <input
                      type="checkbox"
                      checked={selectedDocumentIds.includes(doc.id)}
                      onChange={() => handleDocumentFilter(doc.id)}
                      className="h-4 w-4 rounded border-gray-300 text-primary focus:ring-primary"
                    />
                    <FileText className="h-4 w-4 text-muted-foreground" />
                    <span className="truncate">{doc.original_filename}</span>
                    <span className="text-xs text-muted-foreground">({doc.chunk_count} chunks)</span>
                  </label>
                ))}
              </div>
            )}
          </form>
        </CardContent>
      </Card>

      {/* Results */}
      <Card>
        <CardHeader>
          <CardTitle>Search Results</CardTitle>
          <CardDescription>
            {results 
              ? `${results.total_found} results for "${results.query}" via ${results.search_type} search (${results.latency_ms.toFixed(0)}ms)`
              : 'Enter a query to search your documents'}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {searchMutation.isPending ? (
            <div className="flex items-center justify-center py-12">
              <LoadingSpinner />
              <span className="ml-3 text-muted-foreground">Searching...</span>
            </div>
          ) : results && results.results.length > 0 ? (
            <div className="space-y-3">
              {results.results.map((result: SearchResult, index: number) => (
                <SearchResultCard key={result.chunk_id} result={result} rank={index + 1} />
              ))}
            </div>
          ) : results ? (
            <div className="text-center py-12">
              <Search className="h-12 w-12 mx-auto text-muted-foreground/50 mb-4" />
              <h3 className="text-lg font-medium mb-2">No results found</h3>
              <p className="text-muted-foreground">Try different keywords or adjust your filters</p>
            </div>
          ) : (
            <div className="text-center py-12 text-muted-foreground">
              <Search className="h-12 w-12 mx-auto mb-4 opacity-50" />
              <p>Enter a search query above to find relevant content in your documents</p>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function SearchResultCard({ result, rank }: { result: SearchResult; rank: number }) {
  const getFileIcon = (type: string) => {
    switch (type) {
      case 'pdf': return 'text-red-500'
      case 'docx': return 'text-blue-500'
      case 'txt': return 'text-gray-500'
      case 'md': return 'text-purple-500'
      case 'csv': return 'text-green-500'
      case 'xlsx': return 'text-green-600'
      default: return 'text-gray-500'
    }
  }

  return (
    <div className="border border-border rounded-lg p-4 hover:bg-accent/50 transition-colors">
      <div className="flex items-start gap-3">
        <div className="flex-shrink-0 w-8 h-8 rounded-lg bg-muted flex items-center justify-center">
          <span className={`text-sm font-medium ${getFileIcon(result.document_filename.split('.').pop() || '')}`}>#{rank}</span>
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-2">
            <FileText className={`h-4 w-4 ${getFileIcon(result.document_filename.split('.').pop() || '')}`} />
            <span className="font-medium truncate">{result.document_filename}</span>
            <span className="text-xs text-muted-foreground">Chunk {result.chunk_index}</span>
            <span className={`px-2 py-0.5 rounded text-xs bg-primary/10 text-primary`}>
              {(result.score * 100).toFixed(1)}%
            </span>
            <span className="text-xs text-muted-foreground">{result.search_type}</span>
          </div>
          <p className="text-sm text-foreground/80 line-clamp-3">{result.content}</p>
        </div>
      </div>
    </div>
  )
}