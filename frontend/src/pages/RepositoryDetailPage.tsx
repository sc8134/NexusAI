import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { repositoryApi } from '../services/api'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from '../components/ui/Card'
import { Dialog, DialogTrigger, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../components/ui/Dialog'
import { LoadingSpinner } from '../components/ui/LoadingSpinner'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '../components/ui/Tabs'
import { 
  FileCode, 
  Braces, 
  GitBranch, 
  BookOpen, 
  Play, 
  RefreshCw, 
  Download,
  Search,
  ChevronDown,
  ChevronUp,
  FileText,
  FolderOpen,
  Settings,
  Zap,
  Trash2,
  Copy,
  ExternalLink,
} from 'lucide-react'
import { formatDistanceToNow, format } from 'date-fns'

interface Repository {
  id: string
  workspace_id: string
  name: string
  description: string | null
  repository_type: 'local' | 'github' | 'gitlab' | 'bitbucket'
  source_url: string | null
  local_path: string | null
  default_branch: string
  commit_hash: string | null
  status: 'pending' | 'cloning' | 'parsing' | 'analyzing' | 'indexed' | 'failed'
  error_message: string | null
  metadata: Record<string, unknown>
  language_stats: Record<string, unknown>
  file_count: number
  total_lines: number
  created_at: string
  updated_at: string
  indexed_at: string | null
}

interface RepositoryFile {
  id: string
  repository_id: string
  path: string
  relative_path: string
  language: string
  size_bytes: number
  line_count: number
  content_hash: string
  is_binary: boolean
  is_generated: boolean
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

interface CodeSymbol {
  id: string
  repository_id: string
  file_id: string
  parent_id: string | null
  name: string
  qualified_name: string
  kind: string
  signature: string | null
  docstring: string | null
  start_line: number
  end_line: number
  start_column: number
  end_column: number
  visibility: string | null
  is_async: boolean
  is_static: boolean
  is_abstract: boolean
  decorators: string[]
  type_annotation: string | null
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

interface ArchitectureNode {
  id: string
  repository_id: string
  name: string
  qualified_name: string
  kind: string
  description: string | null
  file_ids: string[]
  symbol_ids: string[]
  metadata: Record<string, unknown>
  x: number | null
  y: number | null
  created_at: string
  updated_at: string
}

interface ArchitectureEdge {
  id: string
  repository_id: string
  source_id: string
  target_id: string
  kind: string
  weight: number
  metadata: Record<string, unknown>
  created_at: string
}

interface Documentation {
  id: string
  repository_id: string
  doc_type: string
  title: string
  content: string
  format: string
  target_symbols: string[]
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

interface Stats {
  repository_id: string
  total_files: number
  total_lines: number
  total_symbols: number
  total_references: number
  languages: Array<{ language: string; file_count: number; line_count: number; percentage: number }>
  symbol_kinds: Record<string, number>
  complexity_score: number
  documentation_coverage: number
}

export function RepositoryDetailPage() {
  const { repositoryId } = useParams<{ repositoryId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [analyzeDialogOpen, setAnalyzeDialogOpen] = useState(false)
  const [includePatterns, setIncludePatterns] = useState('')
  const [excludePatterns, setExcludePatterns] = useState('')
  const [maxFileSize, setMaxFileSize] = useState(1024 * 1024)
  const [docDialogOpen, setDocDialogOpen] = useState(false)
  const [selectedDocTypes, setSelectedDocTypes] = useState<string[]>(['overview', 'architecture'])
  const [viewDoc, setViewDoc] = useState<Documentation | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<any[]>([])
  const [symbolKindFilter, setSymbolKindFilter] = useState<string>('')

  // Fetch repository
  const { data: repoData, isLoading: repoLoading } = useQuery({
    queryKey: ['repository', repositoryId],
    queryFn: () => repositoryApi.get(repositoryId!),
    enabled: !!repositoryId,
  })

  // Fetch stats
  const { data: statsData } = useQuery({
    queryKey: ['repositoryStats', repositoryId],
    queryFn: () => repositoryApi.getStats(repositoryId!),
    enabled: !!repositoryId,
  })

  // Fetch files
  const { data: filesData, isLoading: filesLoading } = useQuery({
    queryKey: ['repositoryFiles', repositoryId],
    queryFn: () => repositoryApi.getFiles(repositoryId!),
    enabled: !!repositoryId,
  })

  // Fetch symbols
  const { data: symbolsData, isLoading: symbolsLoading } = useQuery({
    queryKey: ['repositorySymbols', repositoryId, symbolKindFilter],
    queryFn: () => repositoryApi.getSymbols(repositoryId!, { kind: symbolKindFilter || undefined }),
    enabled: !!repositoryId,
  })

  // Fetch architecture
  const { data: archData } = useQuery({
    queryKey: ['repositoryArchitecture', repositoryId],
    queryFn: () => repositoryApi.getArchitecture(repositoryId!),
    enabled: !!repositoryId,
  })

  // Fetch documentation
  const { data: docsData } = useQuery({
    queryKey: ['repositoryDocs', repositoryId],
    queryFn: () => repositoryApi.getDocumentation(repositoryId!),
    enabled: !!repositoryId,
  })

  // Analyze mutation
  const analyzeMutation = useMutation({
    mutationFn: (data: { include_patterns?: string[]; exclude_patterns?: string[]; max_file_size: number }) =>
      repositoryApi.analyze(repositoryId!, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['repository', repositoryId] })
      queryClient.invalidateQueries({ queryKey: ['repositoryStats', repositoryId] })
      queryClient.invalidateQueries({ queryKey: ['repositoryFiles', repositoryId] })
      queryClient.invalidateQueries({ queryKey: ['repositorySymbols', repositoryId] })
      queryClient.invalidateQueries({ queryKey: ['repositoryArchitecture', repositoryId] })
      toast.success('Analysis started')
      setAnalyzeDialogOpen(false)
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to start analysis')
    },
  })

  // Generate docs mutation
  const generateDocsMutation = useMutation({
    mutationFn: (data: { doc_types: string[] }) =>
      repositoryApi.generateDocumentation(repositoryId!, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['repositoryDocs', repositoryId] })
      toast.success('Documentation generated')
      setDocDialogOpen(false)
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to generate documentation')
    },
  })

  // Search symbols mutation
  const searchMutation = useMutation({
    mutationFn: (query: string) => repositoryApi.searchSymbols(repositoryId!, query),
    onSuccess: (data) => {
      setSearchResults(data.data?.results || [])
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Search failed')
    },
  })

  // Export mutation
  const exportMutation = useMutation({
    mutationFn: (fmt: 'json' | 'markdown') => repositoryApi.export(repositoryId!, fmt),
    onSuccess: (data, fmt) => {
      const blob = new Blob([data.data], { type: fmt === 'json' ? 'application/json' : 'text/markdown' })
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${repoData?.data?.name}_analysis.${fmt === 'json' ? 'json' : 'md'}`
      a.click()
      window.URL.revokeObjectURL(url)
      toast.success('Export downloaded')
    },
    onError: () => toast.error('Export failed'),
  })

  const handleAnalyze = () => {
    analyzeMutation.mutate({
      include_patterns: includePatterns ? includePatterns.split(',').map(s => s.trim()) : undefined,
      exclude_patterns: excludePatterns ? excludePatterns.split(',').map(s => s.trim()) : undefined,
      max_file_size: maxFileSize,
    })
  }

  const handleGenerateDocs = () => {
    generateDocsMutation.mutate({ doc_types: selectedDocTypes })
  }

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    if (searchQuery.trim()) {
      searchMutation.mutate(searchQuery.trim())
    }
  }

  const handleDocTypeToggle = (type: string) => {
    setSelectedDocTypes(prev =>
      prev.includes(type) ? prev.filter(t => t !== type) : [...prev, type]
    )
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'indexed': return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
      case 'cloning':
      case 'parsing':
      case 'analyzing': return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400'
      case 'pending': return 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'
      case 'failed': return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const getKindColor = (kind: string) => {
    const colors: Record<string, string> = {
      class: 'bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-400',
      interface: 'bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-400',
      function: 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400',
      method: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-400',
      module: 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400',
      variable: 'bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-400',
      constant: 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400',
      enum: 'bg-pink-100 text-pink-800 dark:bg-pink-900/30 dark:text-pink-400',
    }
    return colors[kind] || 'bg-gray-100 text-gray-800'
  }

  const getLanguageColor = (lang: string) => {
    const colors: Record<string, string> = {
      python: 'text-blue-500',
      javascript: 'text-yellow-500',
      typescript: 'text-blue-600',
      go: 'text-cyan-500',
      rust: 'text-orange-500',
      java: 'text-red-500',
      cpp: 'text-purple-500',
      csharp: 'text-green-600',
    }
    return colors[lang] || 'text-gray-500'
  }

  if (repoLoading) {
    return <div className="flex items-center justify-center h-64"><LoadingSpinner size="lg" /></div>
  }

  if (!repoData?.data) {
    return <div className="text-center py-12"><p className="text-destructive">Repository not found</p></div>
  }

  const repo = repoData.data
  const stats = statsData?.data
  const files = filesData?.data || []
  const symbols = symbolsData?.data || []
  const architecture = archData?.data
  const docs = docsData?.data || []

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-4">
          <button onClick={() => navigate('/repositories')} className="p-2 rounded hover:bg-accent text-muted-foreground hover:text-foreground">
            <ChevronDown className="h-5 w-5" />
          </button>
          <div>
            <nav className="flex items-center gap-2 text-sm text-muted-foreground mb-2">
              <button onClick={() => navigate('/repositories')} className="hover:text-foreground">Repositories</button>
              <span>/</span>
              <span className="font-medium">{repo.name}</span>
            </nav>
            <h1 className="text-3xl font-bold tracking-tight">{repo.name}</h1>
            {repo.description && <p className="text-muted-foreground mt-1">{repo.description}</p>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2">
            <span className={`px-2 py-0.5 rounded text-xs ${getStatusColor(repo.status ?? '')}`}>
              {repo.status ?? 'unknown'}
            </span>
            {repo.commit_hash && (
              <span className="font-mono text-xs text-muted-foreground">{repo.commit_hash.slice(0, 8)}</span>
            )}
          </div>
          <Dialog open={analyzeDialogOpen} onOpenChange={setAnalyzeDialogOpen}>
            <DialogTrigger asChild>
              <Button disabled={analyzeMutation.isPending || repo.status === 'analyzing'} loading={analyzeMutation.isPending}>
                <Zap className="h-4 w-4 mr-2" />
                Analyze
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Analyze Repository</DialogTitle>
                <DialogDescription>Configure analysis options</DialogDescription>
              </DialogHeader>
              <div className="py-4 space-y-4">
                <div>
                  <label className="block text-sm font-medium mb-1">Include Patterns (comma-separated)</label>
                  <Input
                    value={includePatterns}
                    onChange={(e) => setIncludePatterns(e.target.value)}
                    placeholder="**/*.py,**/*.ts"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">Exclude Patterns (comma-separated)</label>
                  <Input
                    value={excludePatterns}
                    onChange={(e) => setExcludePatterns(e.target.value)}
                    placeholder="**/test/**,**/*.min.js"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">Max File Size (bytes)</label>
                  <Input
                    type="number"
                    value={maxFileSize}
                    onChange={(e) => setMaxFileSize(Number(e.target.value))}
                  />
                </div>
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setAnalyzeDialogOpen(false)}>Cancel</Button>
                <Button onClick={handleAnalyze} disabled={analyzeMutation.isPending} loading={analyzeMutation.isPending}>
                  Start Analysis
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
          <Dialog open={docDialogOpen} onOpenChange={setDocDialogOpen}>
            <DialogTrigger asChild>
              <Button disabled={generateDocsMutation.isPending} loading={generateDocsMutation.isPending}>
                <BookOpen className="h-4 w-4 mr-2" />
                Generate Docs
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-lg">
              <DialogHeader>
                <DialogTitle>Generate Documentation</DialogTitle>
                <DialogDescription>Select documentation types to generate</DialogDescription>
              </DialogHeader>
              <div className="py-4 space-y-3">
                {[
                  { id: 'overview', name: 'Overview', desc: 'Project overview with statistics' },
                  { id: 'architecture', name: 'Architecture', desc: 'High-level architecture diagram' },
                  { id: 'api_reference', name: 'API Reference', desc: 'Complete API reference' },
                  { id: 'module_guide', name: 'Module Guide', desc: 'Module-by-module guide' },
                  { id: 'class_guide', name: 'Class Guide', desc: 'Detailed class documentation' },
                  { id: 'function_guide', name: 'Function Guide', desc: 'Function reference' },
                  { id: 'dependency_graph', name: 'Dependency Graph', desc: 'Module dependencies' },
                  { id: 'usage_example', name: 'Usage Examples', desc: 'Code usage examples' },
                ].map(doc => (
                  <label key={doc.id} className="flex items-start gap-3 cursor-pointer p-3 rounded-lg border hover:bg-accent/50">
                    <input
                      type="checkbox"
                      checked={selectedDocTypes.includes(doc.id)}
                      onChange={() => handleDocTypeToggle(doc.id)}
                      className="h-4 w-4 mt-0.5 rounded border-gray-300 text-primary focus:ring-primary"
                    />
                    <div>
                      <p className="font-medium">{doc.name}</p>
                      <p className="text-sm text-muted-foreground">{doc.desc}</p>
                    </div>
                  </label>
                ))}
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setDocDialogOpen(false)}>Cancel</Button>
                <Button onClick={handleGenerateDocs} disabled={generateDocsMutation.isPending || selectedDocTypes.length === 0} loading={generateDocsMutation.isPending}>
                  Generate
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
          <Button variant="outline" onClick={() => exportMutation.mutate('json' as const)}>
            <Download className="h-4 w-4 mr-2" />
            Export JSON
          </Button>
          <Button variant="outline" onClick={() => exportMutation.mutate('markdown' as const)}>
            <Download className="h-4 w-4 mr-2" />
            Export MD
          </Button>
        </div>
      </div>

      {/* Stats */}
      {stats && (
        <div className="grid gap-4 md:grid-cols-6">
          <StatCard title="Files" value={stats.total_files} icon={FileCode} />
          <StatCard title="Lines" value={stats.total_lines.toLocaleString()} icon={FileText} />
          <StatCard title="Symbols" value={stats.total_symbols} icon={Braces} />
          <StatCard title="References" value={stats.total_references} icon={GitBranch} />
          <StatCard title="Complexity" value={stats.complexity_score.toFixed(1)} icon={Zap} />
          <StatCard title="Doc Coverage" value={`${stats.documentation_coverage.toFixed(1)}%`} icon={BookOpen} />
        </div>
      )}

      {/* Tabs */}
      <Tabs defaultValue="files" className="space-y-4">
        <TabsList className="grid w-full grid-cols-5">
          <TabsTrigger value="files">
            <FileCode className="h-4 w-4 mr-2" />
            Files
          </TabsTrigger>
          <TabsTrigger value="symbols">
            <Braces className="h-4 w-4 mr-2" />
            Symbols
          </TabsTrigger>
          <TabsTrigger value="architecture">
            <GitBranch className="h-4 w-4 mr-2" />
            Architecture
          </TabsTrigger>
          <TabsTrigger value="docs">
            <BookOpen className="h-4 w-4 mr-2" />
            Documentation
          </TabsTrigger>
          <TabsTrigger value="search">
            <Search className="h-4 w-4 mr-2" />
            Search
          </TabsTrigger>
        </TabsList>

        {/* Files Tab */}
        <TabsContent value="files">
          <Card>
            <CardHeader>
              <CardTitle>Repository Files</CardTitle>
              <CardDescription>{files.length} files</CardDescription>
            </CardHeader>
            <CardContent>
              {filesLoading ? (
                <div className="flex items-center justify-center py-12"><LoadingSpinner /></div>
              ) : files.length === 0 ? (
                <div className="text-center py-12 text-muted-foreground">No files found</div>
              ) : (
                <div className="space-y-2 max-h-[600px] overflow-y-auto">
                  {files.map((file: RepositoryFile) => (
                    <FileRow key={file.id} file={file} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Symbols Tab */}
        <TabsContent value="symbols">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle>Code Symbols</CardTitle>
                  <CardDescription>{symbols.length} symbols</CardDescription>
                </div>
                <select
                  value={symbolKindFilter}
                  onChange={(e) => setSymbolKindFilter(e.target.value)}
                  className="px-2 py-1 border border-input rounded text-sm bg-background"
                >
                  <option value="">All Kinds</option>
                  <option value="class">Class</option>
                  <option value="interface">Interface</option>
                  <option value="function">Function</option>
                  <option value="method">Method</option>
                  <option value="module">Module</option>
                  <option value="variable">Variable</option>
                  <option value="constant">Constant</option>
                  <option value="enum">Enum</option>
                </select>
              </div>
            </CardHeader>
            <CardContent>
              {symbolsLoading ? (
                <div className="flex items-center justify-center py-12"><LoadingSpinner /></div>
              ) : symbols.length === 0 ? (
                <div className="text-center py-12 text-muted-foreground">No symbols found</div>
              ) : (
                <div className="space-y-2 max-h-[600px] overflow-y-auto">
                  {symbols.map((symbol: CodeSymbol) => (
                    <SymbolRow key={symbol.id} symbol={symbol} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Architecture Tab */}
        <TabsContent value="architecture">
          <Card>
            <CardHeader>
              <CardTitle>Architecture Graph</CardTitle>
              <CardDescription>Module dependencies and structure</CardDescription>
            </CardHeader>
            <CardContent>
              {architecture && architecture.nodes.length > 0 ? (
                <ArchitectureGraph nodes={architecture.nodes} edges={architecture.edges} />
              ) : (
                <div className="text-center py-12">
                  <GitBranch className="h-12 w-12 mx-auto text-muted-foreground/50 mb-4" />
                  <h3 className="text-lg font-medium mb-2">No architecture data</h3>
                  <p className="text-muted-foreground mb-4">Run analysis to generate architecture graph</p>
                  <Button onClick={() => setAnalyzeDialogOpen(true)}>
                    <Zap className="h-4 w-4 mr-2" />
                    Analyze Repository
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Documentation Tab */}
        <TabsContent value="docs">
          <Card>
            <CardHeader>
              <CardTitle>Generated Documentation</CardTitle>
              <CardDescription>{docs.length} documents</CardDescription>
            </CardHeader>
            <CardContent>
              {docs.length === 0 ? (
                <div className="text-center py-12">
                  <BookOpen className="h-12 w-12 mx-auto text-muted-foreground/50 mb-4" />
                  <h3 className="text-lg font-medium mb-2">No documentation generated</h3>
                  <p className="text-muted-foreground mb-4">Generate documentation from the analyzed code</p>
                  <Button onClick={() => setDocDialogOpen(true)}>
                    <BookOpen className="h-4 w-4 mr-2" />
                    Generate Documentation
                  </Button>
                </div>
              ) : (
                <div className="space-y-3">
                  {docs.map((doc: Documentation) => (
                    <DocRow key={doc.id} doc={doc} onView={() => setViewDoc(doc)} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Search Tab */}
        <TabsContent value="search">
          <Card>
            <CardHeader>
              <CardTitle>Symbol Search</CardTitle>
              <CardDescription>Search symbols semantically</CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSearch} className="mb-4">
                <div className="flex gap-2">
                  <div className="relative flex-1">
                    <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                    <Input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search for functions, classes, variables..."
                      className="pl-10"
                    />
                  </div>
                  <Button type="submit" disabled={!searchQuery.trim() || searchMutation.isPending} loading={searchMutation.isPending}>
                    Search
                  </Button>
                </div>
              </form>
              {searchResults.length > 0 && (
                <div className="space-y-3">
                  {searchResults.map((result: any, index: number) => (
                    <SearchResultRow key={result.symbol?.id || index} result={result} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      {/* Document Viewer Dialog */}
      {viewDoc && (
        <Dialog open={!!viewDoc} onOpenChange={() => setViewDoc(null)}>
          <DialogContent className="max-w-4xl max-h-[80vh]">
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <BookOpen className="h-5 w-5 text-primary" />
                {viewDoc.title}
              </DialogTitle>
              <DialogDescription>Generated {formatDistanceToNow(new Date(viewDoc.created_at), { addSuffix: true })}</DialogDescription>
            </DialogHeader>
            <div className="py-2 prose prose-sm max-h-[60vh] overflow-y-auto">
              {viewDoc.content}
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setViewDoc(null)}>Close</Button>
              <Button onClick={() => navigator.clipboard.writeText(viewDoc.content)} variant="outline">
                <Copy className="h-4 w-4 mr-2" />
                Copy Markdown
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  )
}

function StatCard({ title, value, icon: Icon }: { title: string; value: string | number; icon: React.ComponentType<{ className?: string }> }) {
  return (
    <Card>
      <CardContent className="p-6">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm text-muted-foreground">{title}</p>
            <p className="text-2xl font-bold">{value}</p>
          </div>
          <Icon className="h-8 w-8 text-muted-foreground/50" />
        </div>
      </CardContent>
    </Card>
  )
}

function FileRow({ file }: { file: RepositoryFile }) {
  const getLanguageColor = (lang: string) => {
    const colors: Record<string, string> = {
      python: 'text-blue-500',
      javascript: 'text-yellow-500',
      typescript: 'text-blue-600',
      go: 'text-cyan-500',
      rust: 'text-orange-500',
      java: 'text-red-500',
      cpp: 'text-purple-500',
      csharp: 'text-green-600',
    }
    return colors[lang] || 'text-gray-500'
  }

  return (
    <div className="flex items-center gap-3 p-3 hover:bg-accent/50 rounded-lg transition-colors">
      <FileCode className={`h-6 w-6 ${getLanguageColor(file.language)}`} />
      <div className="flex-1 min-w-0">
        <p className="font-medium truncate">{file.relative_path}</p>
        <div className="flex items-center gap-4 text-xs text-muted-foreground">
          <span className={getLanguageColor(file.language)}>{file.language}</span>
          <span>{file.line_count} lines</span>
          <span>{(file.size_bytes / 1024).toFixed(1)} KB</span>
        </div>
      </div>
    </div>
  )
}

function SymbolRow({ symbol }: { symbol: CodeSymbol }) {
  const getKindColor = (kind: string) => {
    const colors: Record<string, string> = {
      class: 'bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-400',
      interface: 'bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-400',
      function: 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400',
      method: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-400',
      module: 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400',
      variable: 'bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-400',
      constant: 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400',
      enum: 'bg-pink-100 text-pink-800 dark:bg-pink-900/30 dark:text-pink-400',
    }
    return colors[kind] || 'bg-gray-100 text-gray-800'
  }

  return (
    <div className="flex items-center gap-3 p-3 hover:bg-accent/50 rounded-lg transition-colors">
      <span className={`px-2 py-0.5 rounded text-xs ${getKindColor(symbol.kind)}`}>
        {symbol.kind}
      </span>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <span className="font-medium font-mono text-sm">{symbol.name}</span>
          {symbol.is_async && <span className="text-xs text-purple-500">async</span>}
          {symbol.is_static && <span className="text-xs text-gray-500">static</span>}
          {symbol.is_abstract && <span className="text-xs text-orange-500">abstract</span>}
        </div>
        <p className="text-sm text-muted-foreground truncate">{symbol.qualified_name}</p>
        {symbol.signature && (
          <p className="text-xs font-mono text-muted-foreground/70 mt-1">{symbol.signature}</p>
        )}
      </div>
      <span className="text-xs text-muted-foreground">L{symbol.start_line}-{symbol.end_line}</span>
    </div>
  )
}

function ArchitectureGraph({ nodes, edges }: { nodes: ArchitectureNode[]; edges: ArchitectureEdge[] }) {
  // Simple text-based visualization for now
  // In production, use a proper graph library like react-flow or d3
  return (
    <div className="space-y-4">
      <div className="text-sm text-muted-foreground mb-4">
        {nodes.length} nodes, {edges.length} edges
      </div>
      <div className="border border-border rounded-lg p-4 font-mono text-sm max-h-[500px] overflow-y-auto bg-muted/30">
        <pre>{JSON.stringify({ nodes: nodes.map(n => ({ id: n.name, kind: n.kind })), edges: edges.map(e => ({ source: e.source_id, target: e.target_id, kind: e.kind })) }, null, 2)}</pre>
      </div>
      <p className="text-xs text-muted-foreground">Graph visualization - integrate react-flow for interactive view</p>
    </div>
  )
}

function DocRow({ doc, onView }: { doc: Documentation; onView: () => void }) {
  const getTypeColor = (type: string) => {
    const colors: Record<string, string> = {
      overview: 'bg-blue-100 text-blue-800',
      architecture: 'bg-purple-100 text-purple-800',
      api_reference: 'bg-green-100 text-green-800',
      module_guide: 'bg-emerald-100 text-emerald-800',
      class_guide: 'bg-orange-100 text-orange-800',
      function_guide: 'bg-red-100 text-red-800',
      dependency_graph: 'bg-pink-100 text-pink-800',
      usage_example: 'bg-gray-100 text-gray-800',
    }
    return colors[type] || 'bg-gray-100 text-gray-800'
  }

  return (
    <div className="flex items-center gap-4 p-4 hover:bg-accent/50 rounded-lg transition-colors">
      <span className={`px-2 py-1 rounded text-xs ${getTypeColor(doc.doc_type)}`}>
        {doc.doc_type.replace('_', ' ')}
      </span>
      <div className="flex-1 min-w-0">
        <p className="font-medium truncate">{doc.title}</p>
        <p className="text-sm text-muted-foreground">{doc.target_symbols.length} target symbols</p>
      </div>
      <Button variant="ghost" size="icon" onClick={onView}>
        <ExternalLink className="h-4 w-4" />
      </Button>
    </div>
  )
}

function SearchResultRow({ result }: { result: any }) {
  const symbol = result.symbol
  const file = result.file
  const getKindColor = (kind: string) => {
    const colors: Record<string, string> = {
      class: 'bg-blue-100 text-blue-800',
      interface: 'bg-purple-100 text-purple-800',
      function: 'bg-green-100 text-green-800',
      method: 'bg-emerald-100 text-emerald-800',
    }
    return colors[kind] || 'bg-gray-100 text-gray-800'
  }

  return (
    <div className="border border-border rounded-lg p-4 hover:bg-accent/50 transition-colors">
      <div className="flex items-start gap-3">
        <span className={`px-2 py-0.5 rounded text-xs ${getKindColor(symbol?.kind || '')}`}>
          {symbol?.kind || 'unknown'}
        </span>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-medium font-mono text-sm">{symbol?.name || 'Unknown'}</span>
            <span className="text-xs text-muted-foreground">({(result.score * 100).toFixed(1)}%)</span>
          </div>
          <p className="text-sm text-muted-foreground truncate">{symbol?.qualified_name || ''}</p>
          {file && (
            <p className="text-xs text-muted-foreground mt-1">{file.relative_path} · L{symbol?.start_line}-{symbol?.end_line}</p>
          )}
        </div>
      </div>
    </div>
  )
}