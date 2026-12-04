import { useState } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '../components/ui/Card'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '../components/ui/Tabs'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { LoadingSpinner } from '../components/ui/LoadingSpinner'
import {
  User, Database, Brain, Shield, CheckCircle, XCircle,
  RefreshCw, Server, Cpu, HardDrive, GitBranch
} from 'lucide-react'
import { systemApi, chatApi } from '../services/api'

function StatusBadge({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium ${
      ok
        ? 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
        : 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400'
    }`}>
      {ok ? <CheckCircle className="h-3 w-3" /> : <XCircle className="h-3 w-3" />}
      {label}
    </span>
  )
}

export function SettingsPage() {
  const [ollamaUrl, setOllamaUrl] = useState('http://localhost:11434')

  const { data: healthData, isLoading: healthLoading, refetch: refetchHealth } = useQuery({
    queryKey: ['system-health'],
    queryFn: () => systemApi.health(),
    retry: false,
    staleTime: 10_000,
  })

  const { data: statsData, isLoading: statsLoading } = useQuery({
    queryKey: ['system-stats'],
    queryFn: () => systemApi.stats(),
    retry: false,
    staleTime: 15_000,
  })

  const { data: ollamaData, isLoading: ollamaLoading, refetch: refetchOllama } = useQuery({
    queryKey: ['chat-health'],
    queryFn: () => chatApi.health(),
    retry: false,
    staleTime: 10_000,
  })

  const { data: modelsData } = useQuery({
    queryKey: ['models'],
    queryFn: () => chatApi.listModels(),
    retry: false,
    staleTime: 30_000,
  })

  const health = healthData?.data
  const stats = statsData?.data
  const ollama = ollamaData?.data
  const models = modelsData?.data

  const appMode = health?.mode || 'mock'
  const services = health?.services || {}

  const handleCheckOllama = () => {
    refetchOllama()
    toast.success('Checking Ollama...')
  }

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Settings</h1>
        <p className="text-muted-foreground mt-1">Application configuration and system status</p>
      </div>

      <Tabs defaultValue="system" className="space-y-6">
        <TabsList className="grid w-full grid-cols-3">
          <TabsTrigger value="system">
            <Server className="h-4 w-4 mr-2" />
            System
          </TabsTrigger>
          <TabsTrigger value="ai">
            <Brain className="h-4 w-4 mr-2" />
            AI
          </TabsTrigger>
          <TabsTrigger value="about">
            <Shield className="h-4 w-4 mr-2" />
            About
          </TabsTrigger>
        </TabsList>

        {/* System Tab */}
        <TabsContent value="system" className="space-y-4">
          {/* App mode + health */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle>System Status</CardTitle>
                  <CardDescription>Live backend health and infrastructure</CardDescription>
                </div>
                <Button variant="outline" size="sm" onClick={() => refetchHealth()} disabled={healthLoading}>
                  <RefreshCw className={`h-4 w-4 mr-2 ${healthLoading ? 'animate-spin' : ''}`} />
                  Refresh
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {healthLoading ? (
                <div className="flex justify-center py-4"><LoadingSpinner /></div>
              ) : (
                <>
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground flex items-center gap-2">
                      <Cpu className="h-4 w-4" /> App Mode
                    </span>
                    <span className={`px-2 py-0.5 rounded text-xs font-medium ${
                      appMode === 'real'
                        ? 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400'
                        : 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400'
                    }`}>
                      {appMode === 'real' ? 'Real (PostgreSQL)' : 'Mock (in-memory)'}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground flex items-center gap-2">
                      <Database className="h-4 w-4" /> Database
                    </span>
                    <StatusBadge ok={services.database === 'connected'} label={services.database || 'skipped'} />
                  </div>
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground flex items-center gap-2">
                      <Brain className="h-4 w-4" /> Ollama
                    </span>
                    <StatusBadge ok={services.ollama === 'healthy'} label={services.ollama || 'skipped'} />
                  </div>
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground flex items-center gap-2">
                      <Server className="h-4 w-4" /> Redis
                    </span>
                    <StatusBadge ok={services.redis === 'connected'} label={services.redis || 'skipped'} />
                  </div>
                </>
              )}
            </CardContent>
          </Card>

          {/* Stats */}
          <Card>
            <CardHeader>
              <CardTitle>Data Summary</CardTitle>
              <CardDescription>Counts across all workspaces</CardDescription>
            </CardHeader>
            <CardContent>
              {statsLoading ? (
                <div className="flex justify-center py-4"><LoadingSpinner /></div>
              ) : (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
                  {[
                    { label: 'Workspaces', value: stats?.workspaces ?? 0, icon: HardDrive },
                    { label: 'Documents', value: stats?.documents ?? 0, icon: HardDrive },
                    { label: 'Chunks', value: stats?.chunks ?? 0, icon: Database },
                    { label: 'Conversations', value: stats?.conversations ?? 0, icon: Brain },
                    { label: 'Repositories', value: stats?.repositories ?? 0, icon: GitBranch },
                  ].map(({ label, value, icon: Icon }) => (
                    <div key={label} className="rounded-lg border p-3 text-center">
                      <Icon className="h-5 w-5 mx-auto text-muted-foreground mb-1" />
                      <div className="text-2xl font-bold">{value.toLocaleString()}</div>
                      <div className="text-xs text-muted-foreground">{label}</div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* AI Tab */}
        <TabsContent value="ai" className="space-y-4">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle>Ollama Configuration</CardTitle>
                  <CardDescription>Local LLM and embedding server</CardDescription>
                </div>
                <Button variant="outline" size="sm" onClick={handleCheckOllama} disabled={ollamaLoading}>
                  <RefreshCw className={`h-4 w-4 mr-2 ${ollamaLoading ? 'animate-spin' : ''}`} />
                  Check
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">Ollama Base URL</label>
                <div className="flex gap-2">
                  <Input
                    value={ollamaUrl}
                    onChange={(e) => setOllamaUrl(e.target.value)}
                    placeholder="http://localhost:11434"
                    className="flex-1"
                  />
                </div>
                <p className="text-xs text-muted-foreground mt-1">
                  Set in backend .env as <code className="font-mono">OLLAMA_BASE_URL</code>. This field is display-only — restart the backend to apply changes.
                </p>
              </div>

              <div className="rounded-lg border p-4 space-y-3">
                <div className="flex items-center justify-between text-sm">
                  <span className="text-muted-foreground">Connection</span>
                  {ollamaLoading ? (
                    <LoadingSpinner size="sm" />
                  ) : (
                    <StatusBadge ok={ollama?.overall_healthy === true} label={ollama?.overall_healthy ? 'Connected' : 'Not connected'} />
                  )}
                </div>
                <div className="flex items-center justify-between text-sm">
                  <span className="text-muted-foreground">Embedding model</span>
                  <span className="font-mono text-xs">nomic-embed-text (768 dim)</span>
                </div>
                <div className="flex items-center justify-between text-sm">
                  <span className="text-muted-foreground">Provider</span>
                  <span className="font-medium">{models?.provider || 'mock'}</span>
                </div>
              </div>

              {/* Available models */}
              {models?.models && models.models.length > 0 && (
                <div>
                  <p className="text-sm font-medium mb-2">Available models</p>
                  <div className="flex flex-wrap gap-2">
                    {models.models.map((m: string) => (
                      <span key={m} className="px-2 py-1 rounded bg-muted text-xs font-mono">{m}</span>
                    ))}
                  </div>
                </div>
              )}

              <div className="rounded-lg bg-muted p-3 text-sm text-muted-foreground space-y-1">
                <p className="font-medium text-foreground">Setup instructions</p>
                <p>1. Install Ollama from <span className="font-mono">ollama.com</span></p>
                <p>2. Run <span className="font-mono">ollama pull nomic-embed-text</span></p>
                <p>3. Run <span className="font-mono">ollama pull qwen3:8b</span></p>
                <p>4. Start with <span className="font-mono">ollama serve</span></p>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* About Tab */}
        <TabsContent value="about">
          <Card>
            <CardHeader>
              <CardTitle>NexusAI</CardTitle>
              <CardDescription>Personal Intelligence Operating System</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="rounded-lg border p-4 space-y-3">
                {[
                  { label: 'Version', value: health?.version || '0.1.0' },
                  { label: 'Mode', value: appMode === 'real' ? 'Production (PostgreSQL)' : 'Development (mock)' },
                  { label: 'Frontend', value: 'React 18 + TypeScript + Vite' },
                  { label: 'Backend', value: 'FastAPI + Python 3.11+' },
                  { label: 'Database', value: 'PostgreSQL 16 + pgvector' },
                  { label: 'AI', value: 'Ollama (local-first)' },
                  { label: 'Phases built', value: 'Phase 1 → Phase 6' },
                ].map(({ label, value }) => (
                  <div key={label} className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">{label}</span>
                    <span className="font-medium">{value}</span>
                  </div>
                ))}
              </div>
              <p className="text-sm text-muted-foreground">
                NexusAI is fully local-first. No external AI APIs are used — everything runs on your machine via Ollama. All data stays on your device.
              </p>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
