import { Outlet, NavLink, useLocation } from 'react-router-dom'
import { Menu, Home, Settings, GitBranch, Monitor, Network, Brain } from 'lucide-react'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { systemApi } from '../services/api'

const navigation = [
  { name: 'Dashboard', href: '/dashboard', icon: Home },
  { name: 'Repositories', href: '/repositories', icon: GitBranch },
  { name: 'Knowledge Graph', href: '/knowledge-graph', icon: Network },
  { name: 'Desktop', href: '/desktop', icon: Monitor },
  { name: 'Settings', href: '/settings', icon: Settings },
]

export function Layout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)

  const { data: healthData } = useQuery({
    queryKey: ['system-health'],
    queryFn: () => systemApi.health(),
    retry: false,
    staleTime: 30_000,
    refetchInterval: 60_000,
  })

  const health = healthData?.data
  const isReal = health?.mode === 'real'
  const dbOk = health?.services?.database === 'connected'
  const ollamaOk = health?.services?.ollama === 'healthy'

  return (
    <div className="min-h-screen bg-background">
      {/* Mobile overlay */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 bg-card border-r transform transition-transform duration-200 ease-in-out lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
        aria-label="Sidebar navigation"
      >
        <div className="flex h-full flex-col">
          {/* Logo */}
          <div className="flex h-16 items-center gap-2 border-b px-6">
            <div className="h-8 w-8 rounded-lg bg-primary flex items-center justify-center">
              <Brain className="h-5 w-5 text-primary-foreground" />
            </div>
            <span className="font-semibold text-lg">NexusAI</span>
          </div>

          {/* Nav */}
          <nav className="flex-1 space-y-1 p-4" role="navigation" aria-label="Main navigation">
            {navigation.map(({ name, href, icon: Icon }) => (
              <NavLink
                key={name}
                to={href}
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-primary text-primary-foreground'
                      : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
                  }`
                }
              >
                <Icon className="h-5 w-5" aria-hidden="true" />
                {name}
              </NavLink>
            ))}
          </nav>

          {/* Dev mode badge */}
          <div className="border-t p-4 space-y-2">
            <div className="flex items-center gap-2 rounded-lg bg-muted px-3 py-2">
              <div className={`h-2 w-2 rounded-full ${isReal ? 'bg-green-500' : 'bg-yellow-400'}`} />
              <span className="text-xs text-muted-foreground">
                {isReal ? 'Real mode' : 'Mock mode'}
              </span>
            </div>
            {isReal && (
              <div className="flex items-center gap-2 rounded-lg bg-muted px-3 py-2">
                <div className={`h-2 w-2 rounded-full ${dbOk ? 'bg-green-500' : 'bg-red-500'}`} />
                <span className="text-xs text-muted-foreground">DB: {dbOk ? 'connected' : 'offline'}</span>
                <div className={`h-2 w-2 rounded-full ml-2 ${ollamaOk ? 'bg-green-500' : 'bg-orange-400'}`} />
                <span className="text-xs text-muted-foreground">Ollama: {ollamaOk ? 'ok' : 'off'}</span>
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* Main */}
      <div className="lg:pl-64 flex flex-col min-h-screen">
        {/* Header */}
        <header className="sticky top-0 z-30 flex h-16 items-center gap-4 border-b bg-background/95 backdrop-blur px-4 lg:px-6">
          <button
            onClick={() => setSidebarOpen(true)}
            className="lg:hidden p-2 rounded-md text-muted-foreground hover:bg-accent"
            aria-label="Open menu"
          >
            <Menu className="h-6 w-6" />
          </button>
          <div className="flex items-center gap-2">
            <Brain className="h-5 w-5 text-primary" />
            <span className="font-semibold text-sm hidden sm:block">NexusAI</span>
          </div>
          <div className="flex-1" />
          <span className="text-xs text-muted-foreground bg-muted px-2 py-1 rounded">
            Auth disabled in dev
          </span>
        </header>

        {/* Page content */}
        <main className="flex-1 p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
