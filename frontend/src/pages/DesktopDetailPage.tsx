import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { desktopApi } from '../services/api'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from '../components/ui/Card'
import { Dialog, DialogTrigger, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../components/ui/Dialog'
import { LoadingSpinner } from '../components/ui/LoadingSpinner'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '../components/ui/Tabs'
import { 
  FolderPlus, 
  FolderOpen, 
  RefreshCw, 
  Trash2, 
  ChevronRight, 
  Settings, 
  Play, 
  Pause, 
  AlertCircle,
  CheckCircle,
  XCircle,
  Clock,
  RotateCcw,
  Upload,
  Download,
  Activity,
  Search,
  Filter,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
} from 'lucide-react'
import { formatDistanceToNow, format } from 'date-fns'

interface WatchedFolder {
  id: string
  client_id: string
  workspace_id: string | null
  path: string
  name: string
  recursive: boolean
  include_patterns: string[]
  exclude_patterns: string[]
  max_file_size: number
  is_active: boolean
  last_scan: string | null
  file_count: number
  total_size: number
  config: Record<string, unknown>
  created_at: string
  updated_at: string
}

interface SyncItem {
  id: string
  client_id: string
  watched_folder_id: string | null
  workspace_id: string | null
  local_path: string
  relative_path: string
  remote_path: string | null
  status: 'pending' | 'syncing' | 'synced' | 'conflict' | 'error' | 'ignored'
  content_hash: string | null
  size: number
  mime_type: string | null
  last_modified_local: string | null
  last_modified_remote: string | null
  last_sync_attempt: string | null
  error_message: string | null
  retry_count: number
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

interface WatchEvent {
  id: string
  client_id: string
  watched_folder_id: string | null
  event_type: 'created' | 'modified' | 'deleted' | 'moved'
  path: string
  old_path: string | null
  is_directory: boolean
  size: number | null
  metadata: Record<string, unknown>
  created_at: string
}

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

interface SyncStats {
  client_id: string
  total_items: number
  pending: number
  syncing: number
  synced: number
  conflicts: number
  errors: number
  total_size: number
  last_sync: string | null
}

export function DesktopDetailPage() {
  const { clientId } = useParams<{ clientId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [scanDialogOpen, setScanDialogOpen] = useState(false)
  const [folderDialogOpen, setFolderDialogOpen] = useState(false)
  const [newFolderPath, setNewFolderPath] = useState('')
  const [newFolderName, setNewFolderName] = useState('')
  const [newFolderRecursive, setNewFolderRecursive] = useState(true)
  const [newFolderWorkspace, setNewFolderWorkspace] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [filterStatus, setFilterStatus] = useState<string>('')
  const [eventFilterType, setEventFilterType] = useState<string>('')
  const [syncTaskId, setSyncTaskId] = useState<string | null>(null)
  const [syncProgress, setSyncProgress] = useState<{progress: number; total: number; synced: number; failed: number} | null>(null)

  // Fetch client
  const { data: clientData, isLoading: clientLoading } = useQuery({
    queryKey: ['desktopClient', clientId],
    queryFn: () => desktopApi.getClient(clientId!),
    enabled: !!clientId,
  })

  // Fetch folders
  const { data: foldersData, isLoading: foldersLoading } = useQuery({
    queryKey: ['watchedFolders', clientId],
    queryFn: () => desktopApi.listFolders(clientId!),
    enabled: !!clientId,
  })

  // Fetch sync items
  const { data: syncItemsData, isLoading: syncItemsLoading } = useQuery({
    queryKey: ['syncItems', clientId, filterStatus],
    queryFn: () => desktopApi.listSyncItems(clientId!, { status: filterStatus || undefined }),
    enabled: !!clientId,
  })

  // Fetch events
  const { data: eventsData } = useQuery({
    queryKey: ['watchEvents', clientId],
    queryFn: () => desktopApi.listEvents(clientId!),
    enabled: !!clientId,
  })

  // Fetch stats
  const { data: statsData } = useQuery({
    queryKey: ['syncStats', clientId],
    queryFn: () => desktopApi.getSyncStats(clientId!),
    enabled: !!clientId,
  })

  // Poll sync progress
  const { data: syncProgressData } = useQuery({
    queryKey: ['syncProgress', syncTaskId],
    queryFn: () => desktopApi.getSyncProgress(clientId!, syncTaskId!),
    enabled: !!syncTaskId,
    refetchInterval: 1000,
  })

  // Create folder mutation
  const createFolderMutation = useMutation({
    mutationFn: (data: { path: string; name?: string; recursive?: boolean; workspace_id?: string }) =>
      desktopApi.createFolder(clientId!, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['watchedFolders', clientId] })
      toast.success('Folder added')
      setFolderDialogOpen(false)
      setNewFolderPath('')
      setNewFolderName('')
      setNewFolderWorkspace('')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to add folder')
    },
  })

  // Scan folder mutation
  const scanMutation = useMutation({
    mutationFn: (folderId: string) => desktopApi.scanFolder(clientId!, folderId),
    onSuccess: (data, folderId) => {
      queryClient.invalidateQueries({ queryKey: ['watchedFolders', clientId] })
      queryClient.invalidateQueries({ queryKey: ['syncItems', clientId] })
      queryClient.invalidateQueries({ queryKey: ['syncStats', clientId] })
      toast.success('Folder scanned')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to scan folder')
    },
  })

  // Sync mutation
  const syncMutation = useMutation({
    mutationFn: (workspaceId?: string) => desktopApi.sync(clientId!, workspaceId),
    onSuccess: (data) => {
      setSyncTaskId(data.data.task_id)
      setSyncProgress({ progress: 0, total: 0, synced: 0, failed: 0 })
      toast.success('Sync started')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to start sync')
    },
  })

  // Delete folder mutation
  const deleteFolderMutation = useMutation({
    mutationFn: (folderId: string) => desktopApi.deleteFolder(clientId!, folderId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['watchedFolders', clientId] })
      toast.success('Folder removed')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to delete folder')
    },
  )

  // Delete sync item mutation
  const deleteSyncItemMutation = useMutation({
    mutationFn: (itemId: string) => desktopApi.deleteSyncItem(clientId!, itemId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['syncItems', clientId] })
      queryClient.invalidateQueries({ queryKey: ['syncStats', clientId] })
      toast.success('Sync item removed')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.error?.message || 'Failed to delete sync item')
    },
  )

  // Sync progress polling
  if (syncProgressData?.data) {
    setSyncProgress(syncProgressData.data)
    if (syncProgressData.data.progress >= 100) {
      setSyncTaskId(null)
      setSyncProgress(null)
      queryClient.invalidateQueries({ queryKey: ['syncItems', clientId] })
      queryClient.invalidateQueries({ queryKey: ['syncStats', clientId] })
      toast.success('Sync completed')
    }
  }

  const handleScan = (folderId: string) => {
    scanMutation.mutate(folderId)
  }

  const handleSync = () => {
    syncMutation.mutate()
  }

  const handleDeleteFolder = (id: string, name: string) => {
    if (window.confirm(`Remove watched folder "${name}"?`)) {
      deleteFolderMutation.mutate(id)
    }
  }

  const handleDeleteSyncItem = (id: string) => {
    if (window.confirm('Remove this sync item?')) {
      deleteSyncItemMutation.mutate(id)
    }
  }

  // Sync progress polling
  if (syncProgressData?.data) {
    setSyncProgress(syncProgressData.data)
    if (syncProgressData.data.progress >= 100) {
      setSyncTaskId(null)
      setSyncProgress(null)
      queryClient.invalidateQueries({ queryKey: ['syncItems', clientId] })
      queryClient.invalidateQueries({ queryKey: ['syncStats', clientId] })
      toast.success('Sync completed')
    }
  }

  const handleScan = (folderId: string) => {
    scanMutation.mutate(folderId)
  }

  const handleSync = () => {
    syncMutation.mutate()
  }

  const handleDeleteFolder = (id: string, name: string) => {
    if (window.confirm(`Remove watched folder "${name}"?`)) {
      deleteFolderMutation.mutate(id)
    }
  }

  const handleDeleteSyncItem = (id: string) => {
    if (window.confirm('Remove this sync item?')) {
      deleteSyncItemMutation.mutate(id)
    }
  }

  const folders = foldersData?.data?.folders || []
  const syncItems = syncItemsData?.data?.items || []
  const events = eventsData?.data?.events || []
  const stats = statsData?.data

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'online': return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
      case 'syncing': return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400'
      case 'offline': return 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'
      case 'error': return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const getSyncStatusColor = (status: string) => {
    switch (status) {
      case 'synced': return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
      case 'syncing': return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400'
      case 'pending': return 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'
      case 'conflict': return 'bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-400'
      case 'error': return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
      case 'ignored': return 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const getEventColor = (type: string) => {
    switch (type) {
      case 'created': return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
      case 'modified': return 'bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-400'
      case 'deleted': return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
      case 'moved': return 'bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-400'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const getEventIcon = (type: string) => {
    switch (type) {
      case 'created': return <Upload className="h-3 w-3" />
      case 'modified': return <RotateCcw className="h-3 w-3" />
      case 'deleted': return <XCircle className="h-3 w-3" />
      case 'moved': return <Activity className="h-3 w-3" />
      default: return <FileText className="h-3 w-3" />
    }
  }

  if (clientLoading) {
    return <div className="flex items-center justify-center h-64"><LoadingSpinner size="lg" /></div>
  }

  if (!clientData?.data) {
    return <div className="text-center py-12"><p className="text-destructive">Desktop client not found</p></div>
  }

  const client = clientData.data

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-4">
          <button onClick={() => navigate('/desktop')} className="p-2 rounded hover:bg-accent text-muted-foreground hover:text-foreground">
            <ChevronRight className="h-5 w-5 rotate-180" />
          </button>
          <div>
            <nav className="flex items-center gap-2 text-sm text-muted-foreground mb-2">
              <button onClick={() => navigate('/desktop')} className="hover:text-foreground">Desktop</button>
              <span>/</span>
              <span className="font-medium">{client.name}</span>
            </nav>
            <h1 className="text-3xl font-bold tracking-tight">{client.name}</h1>
            <p className="text-muted-foreground mt-1">
              {client.platform} · v{client.client_version} · {client.status}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {syncProgress && (
            <div className="flex items-center gap-2 bg-yellow-50 dark:bg-yellow-900/20 text-yellow-700 dark:text-yellow-300 px-3 py-1 rounded-lg text-sm">
              <Activity className="h-4 w-4 animate-spin" />
              <span>Syncing... {syncProgress.progress.toFixed(0)}%</span>
            </div>
          )}
          <Button onClick={() => setScanDialogOpen(true)} disabled={foldersLoading}>
            <RefreshCw className="h-4 w-4 mr-2" />
            Scan All
          </Button>
          <Button onClick={handleSync} disabled={syncMutation.isPending} loading={syncMutation.isPending}>
            <Upload className="h-4 w-4 mr-2" />
            Sync to Cloud
          </Button>
          <Dialog open={scanDialogOpen} onOpenChange={setScanDialogOpen}>
            <DialogTrigger asChild>
              <Button variant="outline">
                <RefreshCw className="h-4 w-4 mr-2" />
                Scan All Folders
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Scan All Folders</DialogTitle>
                <DialogDescription>This will scan all watched folders for changes and create sync items</DialogDescription>
              </DialogHeader>
              <div className="py-4">
                <p>Are you sure you want to scan all {folders.length} watched folders?</p>
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setScanDialogOpen(false)}>Cancel</Button>
                <Button onClick={() => {
                  folders.forEach(f => scanMutation.mutate(f.id))
                  setScanDialogOpen(false)
                }} disabled={scanMutation.isPending} loading={scanMutation.isPending}>
                  Scan All
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
          <Dialog open={folderDialogOpen} onOpenChange={setFolderDialogOpen}>
            <DialogTrigger asChild>
              <Button>
                <FolderPlus className="h-4 w-4 mr-2" />
                Add Folder
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Add Watched Folder</DialogTitle>
                <DialogDescription>Select a local folder to watch for changes</DialogDescription>
              </DialogHeader>
              <div className="py-4 space-y-4">
                <div>
                  <label className="block text-sm font-medium mb-1">Folder Path</label>
                  <Input
                    value={newFolderPath}
                    onChange={(e) => setNewFolderPath(e.target.value)}
                    placeholder="/path/to/folder"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">Folder Name (optional)</label>
                  <Input
                    value={newFolderName}
                    onChange={(e) => setNewFolderName(e.target.value)}
                    placeholder="My Project"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium mb-1">Workspace (optional)</label>
                  <Input
                    value={newFolderWorkspace}
                    onChange={(e) => setNewFolderWorkspace(e.target.value)}
                    placeholder="Workspace ID"
                  />
                </div>
                <div className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    id="recursive"
                    checked={newFolderRecursive}
                    onChange={(e) => setNewFolderRecursive(e.target.checked)}
                    className="h-4 w-4 rounded border-gray-300 text-primary focus:ring-primary"
                  />
                  <label htmlFor="recursive" className="text-sm">Recursive</label>
                </div>
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => { setFolderDialogOpen(false); setNewFolderPath(''); setNewFolderName(''); setNewFolderWorkspace(''); }}>Cancel</Button>
                <Button onClick={() => createFolderMutation.mutate({ path: newFolderPath, name: newFolderName || undefined, recursive: newFolderRecursive, workspace_id: newFolderWorkspace || undefined })} disabled={!newFolderPath || createFolderMutation.isPending} loading={createFolderMutation.isPending}>
                  Add Folder
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </div>

      {/* Stats */}
      {stats && (
        <div className="grid gap-4 md:grid-cols-6">
          <StatCard title="Total Items" value={stats.total_items} icon={FileText} />
          <StatCard title="Synced" value={stats.synced} icon={CheckCircle} color="text-green-600" />
          <StatCard title="Pending" value={stats.pending} icon={Clock} color="text-gray-600" />
          <StatCard title="Conflicts" value={stats.conflicts} icon={AlertCircle} color="text-orange-600" />
          <StatCard title="Errors" value={stats.errors} icon={XCircle} color="text-red-600" />
          <StatCard title="Total Size" value={(stats.total_size / 1024 / 1024).toFixed(1) + ' MB'} icon={Download} />
        </div>
      )}

      {/* Sync Progress */}
      {syncProgress && (
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm font-medium">Syncing to Cloud</span>
              <span className="text-sm text-muted-foreground">{syncProgress.progress.toFixed(0)}%</span>
            </div>
            <div className="h-2 bg-muted rounded-full overflow-hidden">
              <div className="h-full bg-primary transition-all" style={{ width: `${syncProgress.progress}%` }} />
            </div>
            <div className="flex justify-between text-xs text-muted-foreground mt-2">
              <span>Synced: {syncProgress.synced}</span>
              <span>Failed: {syncProgress.failed}</span>
              <span>Total: {syncProgress.total}</span>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Tabs */}
      <Tabs defaultValue="folders" className="space-y-4">
        <TabsList className="grid w-full grid-cols-4">
          <TabsTrigger value="folders">
            <FolderOpen className="h-4 w-4 mr-2" />
            Folders ({folders.length})
          </TabsTrigger>
          <TabsTrigger value="sync">
            <RefreshCw className="h-4 w-4 mr-2" />
            Sync Items ({syncItems.length})
          </TabsTrigger>
          <TabsTrigger value="events">
            <Activity className="h-4 w-4 mr-2" />
            Events ({events.length})
          </TabsTrigger>
          <TabsTrigger value="stats">
            <Activity className="h-4 w-4 mr-2" />
            Stats
          </TabsTrigger>
        </TabsList>

        {/* Folders Tab */}
        <TabsContent value="folders">
          <Card>
            <CardHeader>
              <CardTitle>Watched Folders</CardTitle>
              <CardDescription>{folders.length} folders being watched</CardDescription>
            </CardHeader>
            <CardContent>
              {foldersLoading ? (
                <div className="flex items-center justify-center py-12"><LoadingSpinner /></div>
              ) : folders.length === 0 ? (
                <div className="text-center py-12">
                  <FolderOpen className="h-12 w-12 mx-auto text-muted-foreground/50 mb-4" />
                  <h3 className="text-lg font-medium mb-2">No watched folders</h3>
                  <p className="text-muted-foreground mb-6">Add a folder to start syncing files to the cloud</p>
                  <Button onClick={() => setFolderDialogOpen(true)}>
                    <FolderPlus className="h-4 w-4 mr-2" />
                    Add Folder
                  </Button>
                </div>
              ) : (
                <div className="space-y-3">
                  {folders.map((folder: WatchedFolder) => (
                    <FolderRow key={folder.id} folder={folder} onScan={() => handleScan(folder.id)} onDelete={() => handleDeleteFolder(folder.id, folder.name)} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Sync Items Tab */}
        <TabsContent value="sync">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle>Sync Items</CardTitle>
                  <CardDescription>{syncItems.length} items</CardDescription>
                </div>
                <select
                  value={filterStatus}
                  onChange={(e) => setFilterStatus(e.target.value)}
                  className="px-2 py-1 border border-input rounded text-sm bg-background"
                >
                  <option value="">All Statuses</option>
                  <option value="pending">Pending</option>
                  <option value="syncing">Syncing</option>
                  <option value="synced">Synced</option>
                  <option value="conflict">Conflict</option>
                  <option value="error">Error</option>
                  <option value="ignored">Ignored</option>
                </select>
              </div>
            </CardHeader>
            <CardContent>
              {syncItemsLoading ? (
                <div className="flex items-center justify-center py-12"><LoadingSpinner /></div>
              ) : syncItems.length === 0 ? (
                <div className="text-center py-12 text-muted-foreground">No sync items found</div>
              ) : (
                <div className="space-y-2 max-h-[600px] overflow-y-auto">
                  {syncItems.map((item: SyncItem) => (
                    <SyncItemRow key={item.id} item={item} onDelete={() => handleDeleteSyncItem(item.id)} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Events Tab */}
        <TabsContent value="events">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle>File System Events</CardTitle>
                  <CardDescription>{events.length} recent events</CardDescription>
                </div>
                <select
                  value={eventFilterType}
                  onChange={(e) => setEventFilterType(e.target.value)}
                  className="px-2 py-1 border border-input rounded text-sm bg-background"
                >
                  <option value="">All Types</option>
                  <option value="created">Created</option>
                  <option value="modified">Modified</option>
                  <option value="deleted">Deleted</option>
                  <option value="moved">Moved</option>
                </select>
              </div>
            </CardHeader>
            <CardContent>
              {events.length === 0 ? (
                <div className="text-center py-12">
                  <Activity className="h-12 w-12 mx-auto text-muted-foreground/50 mb-4" />
                  <h3 className="text-lg font-medium mb-2">No events recorded</h3>
                  <p className="text-muted-foreground">File system events will appear here when files change</p>
                </div>
              ) : (
                <div className="space-y-2 max-h-[600px] overflow-y-auto">
                  {events
                    .filter(e => !eventFilterType || e.event_type === eventFilterType)
                    .map((event: WatchEvent) => (
                      <EventRow key={event.id} event={event} />
                    ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Stats Tab */}
        <TabsContent value="stats">
          {!stats ? (
            <div>
              <Card>
                <CardHeader>
                  <CardTitle>Sync Statistics</CardTitle>
                  <CardDescription>Overview of sync performance</CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="text-center py-12 text-muted-foreground">
                    No statistics available yet. Start syncing to see statistics.
                  </div>
                </CardContent>
              </Card>
            </div>
          ) : (
            <div>
              <Card>
                <CardHeader>
                  <CardTitle>Sync Statistics</CardTitle>
                  <CardDescription>Overview of sync performance</CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="space-y-6">
                    <div className="grid gap-4 md:grid-cols-4">
                      <StatCard title="Total Items" value={stats.total_items} icon={FileText} />
                      <StatCard title="Synced" value={stats.synced} icon={CheckCircle} color="text-green-600" />
                      <StatCard title="Pending" value={stats.pending} icon={Clock} color="text-gray-600" />
                      <StatCard title="Conflicts" value={stats.conflicts} icon={AlertCircle} color="text-orange-600" />
                    </div>
                    <div className="grid gap-4 md:grid-cols-4">
                      <StatCard title="Errors" value={stats.errors} icon={XCircle} color="text-red-600" />
                      <StatCard title="Total Size" value={(stats.total_size / 1024 / 1024).toFixed(1) + ' MB'} icon={Download} />
                      <StatCard title="Last Sync" value={stats.last_sync ? formatDistanceToNow(new Date(stats.last_sync), { addSuffix: true }) : 'Never'} icon={Clock} />
                    </div>
                    <div className="border-t pt-6">
                      <h3 className="font-medium mb-4">Sync Health</h3>
                      <div className="flex items-center gap-4">
                        <div className="flex-1">
                          <div className="flex items-center justify-between text-sm mb-1">
                            <span>Success Rate</span>
                            <span className="font-medium">
                              {stats.total_items > 0 ? ((stats.synced / stats.total_items) * 100).toFixed(1) : 100}%
                            </span>
                          </div>
                          <div className="h-2 bg-muted rounded-full overflow-hidden">
                            <div className="h-full bg-green-500" style={{ width: `${stats.total_items > 0 ? (stats.synced / stats.total_items) * 100 : 100}%` }} />
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </CardContent>
              </Card>
            </div>
          )}
          </TabsContent>
        </Tabs>
      </div>
    </div>
  )
}

function StatCard({ title, value, icon: Icon, color }: { title: string; value: string | number; icon: React.ComponentType<{ className?: string }>; color?: string }) {
  return (
    <Card>
      <CardContent className="p-6">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm text-muted-foreground">{title}</p>
            <p className="text-2xl font-bold">{value}</p>
          </div>
          <Icon className={`h-8 w-8 ${color || 'text-muted-foreground/50'}`} />
        </div>
      </CardContent>
    </Card>
  )
}

function FolderRow({ folder, onScan, onDelete }: { folder: WatchedFolder; onScan: () => void; onDelete: () => void }) {
  const getStatusColor = (active: boolean) => active
    ? 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
    : 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'

  return (
    <div className="flex items-center gap-4 p-4 hover:bg-accent/50 rounded-lg transition-colors">
      <div className="p-2 bg-primary/10 rounded-lg flex-shrink-0">
        <FolderOpen className="h-6 w-6 text-primary" />
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <h3 className="font-medium truncate">{folder.name}</h3>
          <span className={`px-2 py-0.5 rounded text-xs ${folder.is_active ? 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400' : 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'}`}>
            {folder.is_active ? 'Active' : 'Inactive'}
          </span>
        </div>
        <p className="text-sm text-muted-foreground truncate max-w-md">{folder.path}</p>
        <div className="flex items-center gap-4 text-sm text-muted-foreground mt-1">
          <span>{folder.file_count} files</span>
          <span>{(folder.total_size / 1024 / 1024).toFixed(1)} MB</span>
          {folder.last_scan && <span>Last scan: {formatDistanceToNow(new Date(folder.last_scan), { addSuffix: true })}</span>}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <Button variant="ghost" size="icon" onClick={onScan} aria-label="Scan folder">
          <RefreshCw className="h-4 w-4" />
        </Button>
        <Button variant="ghost" size="icon" onClick={onDelete} className="text-muted-foreground hover:text-destructive" aria-label="Delete folder">
          <Trash2 className="h-4 w-4" />
        </Button>
      </div>
    </div>
  )
}

function SyncItemRow({ item, onDelete }: { item: SyncItem; onDelete: () => void }) {
  const getStatusColor = (status: string) => {
    switch (status) {
      case 'synced': return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
      case 'syncing': return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400'
      case 'pending': return 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'
      case 'conflict': return 'bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-400'
      case 'error': return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
      case 'ignored': return 'bg-gray-100 text-gray-800 dark:bg-gray-900/30 dark:text-gray-400'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const getMimeIcon = (mime: string | null) => {
    if (!mime) return '📄'
    if (mime.startsWith('text/')) return '📝'
    if (mime.startsWith('image/')) return '🖼️'
    if (mime.startsWith('application/pdf')) return '📕'
    if (mime.includes('word') || mime.includes('document')) return '📄'
    if (mime.includes('spreadsheet') || mime.includes('excel')) return '📊'
    if (mime.includes('zip') || mime.includes('archive')) return '📦'
    return '📄'
  }

  return (
    <div className="flex items-center gap-4 p-3 hover:bg-accent/50 rounded-lg transition-colors">
      <span className="text-2xl">{getMimeIcon(item.mime_type)}</span>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <span className="font-medium truncate">{item.relative_path}</span>
          <span className={`px-2 py-0.5 rounded text-xs ${getStatusColor(item.status)}`}>
            {item.status}
          </span>
        </div>
        <p className="text-sm text-muted-foreground truncate">{item.local_path}</p>
        {item.error_message && (
          <p className="text-sm text-red-600 mt-1">{item.error_message}</p>
        )}
      </div>
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <span>{(item.size / 1024).toFixed(1)} KB</span>
        {item.last_modified_local && <span>Local: {formatDistanceToNow(new Date(item.last_modified_local), { addSuffix: true })}</span>}
        {item.last_modified_remote && <span>Remote: {formatDistanceToNow(new Date(item.last_modified_remote), { addSuffix: true })}</span>}
      </div>
      <Button variant="ghost" size="icon" onClick={onDelete} className="text-muted-foreground hover:text-destructive" aria-label="Delete sync item">
        <Trash2 className="h-4 w-4" />
      </Button>
    </div>
  )
}

function EventRow({ event }: { event: WatchEvent }) {
  const getEventColor = (type: string) => {
    switch (type) {
      case 'created': return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
      case 'modified': return 'bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-400'
      case 'deleted': return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
      case 'moved': return 'bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-400'
      default: return 'bg-gray-100 text-gray-800'
    }
  }

  const getEventIcon = (type: string) => {
    switch (type) {
      case 'created': return <Upload className="h-3 w-3" />
      case 'modified': return <RotateCcw className="h-3 w-3" />
      case 'deleted': return <XCircle className="h-3 w-3" />
      case 'moved': return <Activity className="h-3 w-3" />
      default: return <FileText className="h-3 w-3" />
    }
  }

  return (
    <div className="flex items-center gap-3 p-3 hover:bg-accent/50 rounded-lg transition-colors">
      <span className={`p-1.5 rounded ${getEventColor(event.event_type)}`}>
        {getEventIcon(event.event_type)}
      </span>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <span className="font-medium truncate">{event.path}</span>
          <span className={`px-2 py-0.5 rounded text-xs ${getEventColor(event.event_type)}`}>
            {event.event_type}
          </span>
        </div>
        {event.old_path && <p className="text-sm text-muted-foreground">from {event.old_path}</p>}
        <p className="text-xs text-muted-foreground">{formatDistanceToNow(new Date(event.created_at), { addSuffix: true })}</p>
      </div>
      {event.is_directory && <span className="px-2 py-0.5 rounded text-xs bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-400">Directory</span>}
    </div>
  )
}