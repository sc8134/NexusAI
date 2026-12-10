import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { repositoryApi, workspaceApi } from '../services/api'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from '../components/ui/Card'
import { Dialog, DialogTrigger, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../components/ui/Dialog'
import { LoadingSpinner } from '../components/ui/LoadingSpinner'
import { Plus, GitBranch, FolderGit2, ExternalLink, Trash2, Search, Loader2, ChevronDown, ChevronUp } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'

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

export function RepositoriesPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [createDialogOpen, setCreateDialogOpen] = useState(false)
  const [cloneDialogOpen, setCloneDialogOpen] = useState(false)
  const [newRepoName, setNewRepoName] = useState('')
  const [newRepoDescription, setNewRepoDescription] = useState('')
  const [newRepoPath, setNewRepoPath] = useState('')
  const [cloneUrl, setCloneUrl] = useState('')
  const [cloneBranch, setCloneBranch] = useState('main')
  const [cloneToken, setCloneToken] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [filterStatus, setFilterStatus] = useState<string>('')

  const { data: workspacesData } = useQuery({
    queryKey: ['workspaces'],
    queryFn: () => workspaceApi.list(),
  })
  const firstWorkspaceId = workspacesData?.data?.workspaces?.[0]?.id || ''

  const { data: reposData, isLoading } = useQuery({
    queryKey: ['repositories'],
    queryFn: () => repositoryApi.list(),
  })

  const createMutation = useMutation({
    mutationFn: (data: { name: string; description?: string; local_path?: string }) =>
      repositoryApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['repositories'] })
      toast.success('Repository created')
      setCreateDialogOpen(false)
      setNewRepoName('')
      setNewRepoDescription('')
      setNewRepoPath('')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to create repository')
    },
  })

  const cloneMutation = useMutation({
    mutationFn: (data: { source_url: string; branch?: string; access_token?: string; workspace_id: string }) =>
      repositoryApi.clone(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['repositories'] })
      toast.success('Repository cloning started')
      setCloneDialogOpen(false)
      setCloneUrl('')
      setCloneBranch('main')
      setCloneToken('')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to clone repository')
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => repositoryApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['repositories'] })
      toast.success('Repository deleted')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to delete repository')
    },
  })

  const handleDelete = (id: string, name: string) => {
    if (window.confirm(`Delete repository "${name}"?`)) {
      deleteMutation.mutate(id)
    }
  }

  const handleNavigate = (id: string) => {
    navigate(`/repositories/${id}`)
  }

  const repositories = reposData?.data?.repositories || []
  const filteredRepos = repositories.filter((repo) => {
    const matchesSearch = repo.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      repo.description?.toLowerCase().includes(searchQuery.toLowerCase())
    const matchesStatus = !filterStatus || repo.status === filterStatus
    return matchesSearch && matchesStatus
  })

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

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'github': return <GitBranch className="h-5 w-5 text-muted-foreground" />
      case 'local': return <FolderGit2 className="h-5 w-5 text-muted-foreground" />
      default: return <ExternalLink className="h-5 w-5 text-muted-foreground" />
    }
  }

  if (isLoading) {
    return <div className="flex items-center justify-center h-64"><LoadingSpinner size="lg" /></div>
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Repositories</h1>
          <p className="text-muted-foreground mt-1">Manage your code repositories for analysis</p>
        </div>
        <div className="flex items-center gap-2">
          <Dialog open={createDialogOpen} onOpenChange={setCreateDialogOpen}>
            <DialogTrigger asChild>
              <Button variant="outline">
                <Plus className="h-4 w-4 mr-2" />
                Add Local
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Add Local Repository</DialogTitle>
                <DialogDescription>Add a repository from your local filesystem</DialogDescription>
              </DialogHeader>
              <div className="py-4 space-y-4">
                <div>
                  <label className="block text-sm font-medium mb-1">Name</label>
                  <Input
                    value={newRepoName}
                    onChange={(e) => setNewRepoName(e.target.value)}
                    placeholder="My Project"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">Description (optional)</label>
                  <Input
                    value={newRepoDescription}
                    onChange={(e) => setNewRepoDescription(e.target.value)}
                    placeholder="Project description"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">Local Path</label>
                  <Input
                    value={newRepoPath}
                    onChange={(e) => setNewRepoPath(e.target.value)}
                    placeholder="/path/to/repository"
                  />
                </div>
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setCreateDialogOpen(false)}>Cancel</Button>
                <Button onClick={() => createMutation.mutate({ name: newRepoName, description: newRepoDescription, local_path: newRepoPath })} disabled={!newRepoName || createMutation.isPending} loading={createMutation.isPending}>
                  Create
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>

          <Dialog open={cloneDialogOpen} onOpenChange={setCloneDialogOpen}>
            <DialogTrigger asChild>
              <Button>
                <GitBranch className="h-4 w-4 mr-2" />
                Clone from Git
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Clone Repository</DialogTitle>
                <DialogDescription>Clone a repository from GitHub, GitLab, or Bitbucket</DialogDescription>
              </DialogHeader>
              <div className="py-4 space-y-4">
                <div>
                  <label className="block text-sm font-medium mb-1">Repository URL</label>
                  <Input
                    value={cloneUrl}
                    onChange={(e) => setCloneUrl(e.target.value)}
                    placeholder="https://github.com/user/repo.git"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">Branch (optional)</label>
                  <Input
                    value={cloneBranch}
                    onChange={(e) => setCloneBranch(e.target.value)}
                    placeholder="main"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">Access Token (optional, for private repos)</label>
                  <Input
                    type="password"
                    value={cloneToken}
                    onChange={(e) => setCloneToken(e.target.value)}
                    placeholder="ghp_xxx"
                  />
                </div>
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setCloneDialogOpen(false)}>Cancel</Button>
                <Button onClick={() => cloneMutation.mutate({ source_url: cloneUrl, branch: cloneBranch, access_token: cloneToken, workspace_id: firstWorkspaceId })} disabled={!cloneUrl || cloneMutation.isPending} loading={cloneMutation.isPending}>
                  Clone
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </div>

      {/* Search and Filters */}
      <Card>
        <CardContent className="p-4 pt-6">
          <div className="flex gap-4 flex-wrap">
            <div className="relative flex-1 min-w-[250px]">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search repositories..."
                className="pl-10"
              />
            </div>
            <select
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="px-3 py-2 border border-input rounded-md bg-background text-sm min-w-[150px]"
            >
              <option value="">All Statuses</option>
              <option value="pending">Pending</option>
              <option value="cloning">Cloning</option>
              <option value="parsing">Parsing</option>
              <option value="analyzing">Analyzing</option>
              <option value="indexed">Indexed</option>
              <option value="failed">Failed</option>
            </select>
          </div>
        </CardContent>
      </Card>

      {/* Repository List */}
      <Card>
        <CardContent className="p-0">
          {filteredRepos.length === 0 ? (
            <div className="text-center py-16">
              <FolderGit2 className="h-16 w-16 mx-auto text-muted-foreground/50 mb-4" />
              <h3 className="text-lg font-medium mb-2">No repositories found</h3>
              <p className="text-muted-foreground mb-6">Add a local repository or clone from Git to get started</p>
              <div className="flex items-center justify-center gap-2">
                <Button onClick={() => setCreateDialogOpen(true)}>
                  <Plus className="h-4 w-4 mr-2" />
                  Add Local
                </Button>
                <Button onClick={() => setCloneDialogOpen(true)} variant="outline">
                  <GitBranch className="h-4 w-4 mr-2" />
                  Clone from Git
                </Button>
              </div>
            </div>
          ) : (
            <div className="divide-y divide-border">
              {filteredRepos.map((repo) => (
                <div
                  key={repo.id}
                  className="p-4 hover:bg-accent/50 transition-colors cursor-pointer flex items-center justify-between"
                  onClick={() => handleNavigate(repo.id)}
                >
                  <div className="flex items-center gap-4 min-w-0">
                    <div className="p-2 bg-primary/10 rounded-lg flex-shrink-0">
                      {getTypeIcon(repo.repository_type ?? '')}
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <h3 className="font-medium truncate">{repo.name}</h3>
                        <span className={`px-2 py-0.5 rounded text-xs ${getStatusColor(repo.status ?? '')}`}>
                          {repo.status ?? 'unknown'}
                        </span>
                      </div>
                      {repo.description && (
                        <p className="text-sm text-muted-foreground truncate max-w-md">{repo.description}</p>
                      )}
                      <div className="flex items-center gap-4 text-xs text-muted-foreground mt-1">
                        <span>{repo.file_count} files</span>
                        <span>{(repo.total_lines ?? 0).toLocaleString()} lines</span>
                        {repo.commit_hash && <span>{repo.commit_hash.slice(0, 8)}</span>}
                        <span>{formatDistanceToNow(new Date(repo.updated_at), { addSuffix: true })}</span>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={(e) => { e.stopPropagation(); handleDelete(repo.id, repo.name); }}
                      className="text-muted-foreground hover:text-destructive"
                      aria-label="Delete repository"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                    <ChevronDown className="h-4 w-4 text-muted-foreground" />
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}