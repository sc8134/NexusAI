import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { desktopApi } from '../services/api'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from '../components/ui/Card'
import { Dialog, DialogTrigger, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../components/ui/Dialog'
import { LoadingSpinner } from '../components/ui/LoadingSpinner'
import { Plus, Monitor, Cpu, Globe, Activity, Trash2, ChevronRight, Settings, RefreshCw } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'

interface DesktopClient {
  id: string
  user_id: string
  name: string
  platform: string
  platform_version: string | null
  client_version: string
  status: 'online' | 'offline' | 'syncing' | 'error'
  last_seen: string | null
  last_sync: string | null
  config: Record<string, unknown>
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

export function DesktopPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [createDialogOpen, setCreateDialogOpen] = useState(false)
  const [newClientName, setNewClientName] = useState('')
  const [newClientPlatform, setNewClientPlatform] = useState('')
  const [newClientVersion, setNewClientVersion] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [filterStatus, setFilterStatus] = useState<string>('')

  const { data: clientsData, isLoading } = useQuery({
    queryKey: ['desktopClients'],
    queryFn: () => desktopApi.listClients(),
  })

  const createMutation = useMutation({
    mutationFn: (data: { name: string; platform: string; client_version: string }) =>
      desktopApi.createClient(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['desktopClients'] })
      toast.success('Desktop client registered')
      setCreateDialogOpen(false)
      setNewClientName('')
      setNewClientPlatform('')
      setNewClientVersion('')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to register client')
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => desktopApi.deleteClient(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['desktopClients'] })
      toast.success('Client removed')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to delete client')
    },
  })

  const handleDelete = (id: string, name: string) => {
    if (window.confirm(`Remove desktop client "${name}"?`)) {
      deleteMutation.mutate(id)
    }
  }

  const handleNavigate = (id: string) => {
    navigate(`/desktop/${id}`)
  }

  const clients = clientsData?.data?.clients || []
  const filteredClients = clients.filter((client: { name: string; platform: string; status: string }) => {
    const matchesSearch = client.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      client.platform.toLowerCase().includes(searchQuery.toLowerCase())
    const matchesStatus = !filterStatus || client.status === filterStatus
    return matchesSearch && matchesStatus
  })

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'online': return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
      case 'syncing': return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400'
      case 'offline': return 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'
      case 'error': return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const getPlatformIcon = (platform: string) => {
    switch (platform.toLowerCase()) {
      case 'windows': return <Monitor className="h-5 w-5" />
      case 'macos': return <Monitor className="h-5 w-5" />
      case 'linux': return <Cpu className="h-5 w-5" />
      default: return <Globe className="h-5 w-5" />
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
          <h1 className="text-3xl font-bold tracking-tight">Desktop Companion</h1>
          <p className="text-muted-foreground mt-1">Manage your local desktop agents and folder synchronization</p>
        </div>
        <Dialog open={createDialogOpen} onOpenChange={setCreateDialogOpen}>
          <DialogTrigger asChild>
            <Button>
              <Plus className="h-4 w-4 mr-2" />
              Register Client
            </Button>
          </DialogTrigger>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Register Desktop Client</DialogTitle>
              <DialogDescription>Register a new desktop agent to sync folders with NexusAI</DialogDescription>
            </DialogHeader>
            <div className="py-4 space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">Client Name</label>
                <Input
                  value={newClientName}
                  onChange={(e) => setNewClientName(e.target.value)}
                  placeholder="My Desktop"
                />
              </div>
              <div>
                <label className="block text-sm font-medium mb-1">Platform</label>
                <Input
                  value={newClientPlatform}
                  onChange={(e) => setNewClientPlatform(e.target.value)}
                  placeholder="windows / macos / linux"
                />
              </div>
              <div>
                <label className="block text-sm font-medium mb-1">Client Version</label>
                <Input
                  value={newClientVersion}
                  onChange={(e) => setNewClientVersion(e.target.value)}
                  placeholder="1.0.0"
                />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateDialogOpen(false)}>Cancel</Button>
              <Button onClick={() => createMutation.mutate({ name: newClientName, platform: newClientPlatform, client_version: newClientVersion })} disabled={!newClientName || !newClientPlatform || !newClientVersion || createMutation.isPending} loading={createMutation.isPending}>
                Register
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </div>

      {/* Search and Filters */}
      <Card>
        <CardContent className="p-4 pt-6">
          <div className="flex gap-4 flex-wrap">
            <div className="relative flex-1 min-w-[250px]">
              <Input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search clients..."
                className="pl-10"
              />
            </div>
            <select
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="px-3 py-2 border border-input rounded-md bg-background text-sm min-w-[150px]"
            >
              <option value="">All Statuses</option>
              <option value="online">Online</option>
              <option value="syncing">Syncing</option>
              <option value="offline">Offline</option>
              <option value="error">Error</option>
            </select>
          </div>
        </CardContent>
      </Card>

      {/* Client List */}
      <Card>
        <CardContent className="p-0">
          {filteredClients.length === 0 ? (
            <div className="text-center py-16">
              <Monitor className="h-16 w-16 mx-auto text-muted-foreground/50 mb-4" />
              <h3 className="text-lg font-medium mb-2">No desktop clients found</h3>
              <p className="text-muted-foreground mb-6">Register your first desktop agent to start syncing folders</p>
              <Button onClick={() => setCreateDialogOpen(true)}>
                <Plus className="h-4 w-4 mr-2" />
                Register Client
              </Button>
            </div>
          ) : (
            <div className="divide-y divide-border">
              {filteredClients.map((client: DesktopClient) => (
                <div
                  key={client.id}
                  className="p-4 hover:bg-accent/50 transition-colors cursor-pointer flex items-center justify-between"
                  onClick={() => handleNavigate(client.id)}
                >
                  <div className="flex items-center gap-4 min-w-0">
                    <div className="p-2 bg-primary/10 rounded-lg flex-shrink-0">
                      {getPlatformIcon(client.platform)}
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <h3 className="font-medium truncate">{client.name}</h3>
                        <span className={`px-2 py-0.5 rounded text-xs ${getStatusColor(client.status)}`}>
                          {client.status}
                        </span>
                      </div>
                      <div className="flex items-center gap-4 text-sm text-muted-foreground mt-1">
                        <span>{client.platform}</span>
                        <span>v{client.client_version}</span>
                        <span>{client.last_seen ? formatDistanceToNow(new Date(client.last_seen), { addSuffix: true }) : 'Never seen'}</span>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={(e) => { e.stopPropagation(); navigate(`/desktop/${client.id}/folders`); }}
                      className="text-muted-foreground hover:text-foreground"
                      aria-label="Manage folders"
                    >
                      <Settings className="h-4 w-4" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={(e) => { e.stopPropagation(); handleDelete(client.id, client.name); }}
                      className="text-muted-foreground hover:text-destructive"
                      aria-label="Delete client"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                    <ChevronRight className="h-4 w-4 text-muted-foreground" />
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