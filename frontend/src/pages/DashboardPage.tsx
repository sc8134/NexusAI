import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { workspaceApi, systemApi } from '../services/api'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from '../components/ui/Card'
import { Dialog, DialogTrigger, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../components/ui/Dialog'
import { LoadingSpinner } from '../components/ui/LoadingSpinner'
import { Plus, FolderOpen, Search, Settings, MoreVertical, Trash2, Edit2, Brain, Database, GitBranch, MessageSquare } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'

interface Workspace {
  id: string
  name: string
  description: string | null
  owner_id: string
  is_active: boolean
  settings: Record<string, unknown>
  created_at: string
  updated_at: string
  member_count: number
  document_count: number
}

export function DashboardPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [createDialogOpen, setCreateDialogOpen] = useState(false)
  const [newWorkspaceName, setNewWorkspaceName] = useState('')
  const [newWorkspaceDescription, setNewWorkspaceDescription] = useState('')

  const { data: workspacesData, isLoading, error } = useQuery({
    queryKey: ['workspaces'],
    queryFn: () => workspaceApi.list(),
  })

  const { data: statsData } = useQuery({
    queryKey: ['system-stats'],
    queryFn: () => systemApi.stats(),
    retry: false,
    staleTime: 30_000,
  })

  // Create workspace mutation
  const createMutation = useMutation({
    mutationFn: (data: { name: string; description?: string }) => workspaceApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workspaces'] })
      toast.success('Workspace created')
      setCreateDialogOpen(false)
      setNewWorkspaceName('')
      setNewWorkspaceDescription('')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to create workspace')
    },
  })

  // Delete workspace mutation
  const deleteMutation = useMutation({
    mutationFn: (id: string) => workspaceApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workspaces'] })
      toast.success('Workspace deleted')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to delete workspace')
    },
  })

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault()
    if (!newWorkspaceName.trim()) return
    createMutation.mutate({ name: newWorkspaceName.trim(), description: newWorkspaceDescription.trim() })
  }

  const handleDelete = (id: string, name: string) => {
    if (window.confirm(`Are you sure you want to delete "${name}"? This action cannot be undone.`)) {
      deleteMutation.mutate(id)
    }
  }

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  if (error) {
    return (
      <div className="text-center py-12">
        <p className="text-destructive">Failed to load workspaces</p>
        <Button onClick={() => queryClient.invalidateQueries({ queryKey: ['workspaces'] })} variant="outline" className="mt-4">
          Try again
        </Button>
      </div>
    )
  }

  const workspaces = workspacesData?.data?.workspaces || workspacesData?.data?.items || []
  const stats = statsData?.data

  return (
    <div className="space-y-6">
      {/* Stats bar */}
      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {[
            { label: 'Workspaces', value: stats.workspaces, icon: FolderOpen, href: '/dashboard' },
            { label: 'Documents', value: stats.documents, icon: Database, href: null },
            { label: 'Repositories', value: stats.repositories, icon: GitBranch, href: '/repositories' },
            { label: 'Conversations', value: stats.conversations, icon: MessageSquare, href: null },
          ].map(({ label, value, icon: Icon, href }) => (
            <div
              key={label}
              className={`rounded-lg border p-4 flex items-center gap-3 ${href ? 'cursor-pointer hover:bg-accent/50 transition-colors' : ''}`}
              onClick={() => href && navigate(href)}
            >
              <Icon className="h-5 w-5 text-primary flex-shrink-0" />
              <div>
                <div className="text-2xl font-bold leading-none">{value ?? 0}</div>
                <div className="text-xs text-muted-foreground mt-1">{label}</div>
              </div>
            </div>
          ))}
        </div>
      )}
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Workspaces</h1>
          <p className="text-muted-foreground mt-1">Organize your knowledge and projects</p>
        </div>
        <Dialog open={createDialogOpen} onOpenChange={setCreateDialogOpen}>
          <DialogTrigger asChild>
            <Button onClick={() => setCreateDialogOpen(true)}>
              <Plus className="h-4 w-4 mr-2" />
              New Workspace
            </Button>
          </DialogTrigger>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Create Workspace</DialogTitle>
              <DialogDescription>Give your workspace a name and optional description</DialogDescription>
            </DialogHeader>
            <form onSubmit={handleCreate}>
              <div className="space-y-4 py-4">
                <Input
                  label="Name"
                  placeholder="My Research Project"
                  value={newWorkspaceName}
                  onChange={(e) => setNewWorkspaceName(e.target.value)}
                  autoFocus
                />
                <Input
                  label="Description (optional)"
                  placeholder="A workspace for AI research documents"
                  value={newWorkspaceDescription}
                  onChange={(e) => setNewWorkspaceDescription(e.target.value)}
                />
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setCreateDialogOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" loading={createMutation.isPending}>
                  Create
                </Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>
      </div>

      {/* Workspaces Grid */}
      {workspaces.length === 0 ? (
        <Card className="text-center py-12">
          <CardContent>
            <FolderOpen className="h-12 w-12 mx-auto text-muted-foreground/50 mb-4" />
            <h3 className="text-lg font-medium mb-2">No workspaces yet</h3>
            <p className="text-muted-foreground mb-6">Create your first workspace to start organizing your knowledge</p>
            <Button onClick={() => setCreateDialogOpen(true)}>
              <Plus className="h-4 w-4 mr-2" />
              Create Workspace
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {workspaces.map((workspace: Workspace) => (
            <WorkspaceCard
              key={workspace.id}
              workspace={workspace}
              onNavigate={() => navigate(`/workspace/${workspace.id}`)}
              onDelete={() => handleDelete(workspace.id, workspace.name)}
            />
          ))}
        </div>
      )}
    </div>
  )
}

function WorkspaceCard({ workspace, onNavigate, onDelete }: { workspace: Workspace; onNavigate: () => void; onDelete: () => void }) {
  return (
    <Card className="group hover:shadow-md transition-shadow cursor-pointer" onClick={onNavigate}>
      <CardContent className="p-6">
        <div className="flex items-start justify-between">
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 mb-2">
              <FolderOpen className="h-5 w-5 text-primary" />
              <h3 className="font-semibold truncate">{workspace.name}</h3>
            </div>
            {workspace.description && (
              <p className="text-sm text-muted-foreground line-clamp-2 mb-3">{workspace.description}</p>
            )}
            <div className="flex items-center gap-4 text-xs text-muted-foreground">
              <span>{workspace.document_count} documents</span>
              <span>{workspace.member_count} members</span>
            </div>
          </div>
          <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
            <button
              onClick={(e) => { e.stopPropagation(); onDelete(); }}
              className="p-1.5 rounded hover:bg-accent text-muted-foreground hover:text-destructive"
              aria-label="Delete workspace"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        </div>
        <div className="mt-4 pt-4 border-t flex items-center justify-between text-xs text-muted-foreground">
          <span>Updated {formatDistanceToNow(new Date(workspace.updated_at), { addSuffix: true })}</span>
        </div>
      </CardContent>
    </Card>
  )
}