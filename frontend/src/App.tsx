import React from 'react'
import { Routes, Route, Navigate, Outlet } from 'react-router-dom'
import { Layout } from './layouts/Layout'
import { DashboardPage } from './pages/DashboardPage'
import { WorkspacePage } from './pages/WorkspacePage'
import { SettingsPage } from './pages/SettingsPage'
import { RepositoriesPage } from './pages/RepositoriesPage'
import { RepositoryDetailPage } from './pages/RepositoryDetailPage'
import { DesktopPage } from './pages/DesktopPage'
import { DesktopDetailPage } from './pages/DesktopDetailPage'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'
import { KnowledgeGraphPage } from './pages/KnowledgeGraphPage'
import { useAuth } from './hooks/useAuth'
import { ErrorBoundary } from './components/ui/ErrorBoundary'

const IS_DEV_MODE = import.meta.env.VITE_DEV_MODE === 'true'

/** Passes through in dev mode; redirects to /login when no user. */
function PrivateRoute() {
  const { user, loading } = useAuth()
  if (IS_DEV_MODE) return <Layout />
  if (loading) return null
  return user ? <Layout /> : <Navigate to="/login" replace />
}

/** Redirects authenticated users away from login/register in real mode. */
function PublicRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth()
  if (IS_DEV_MODE) return <Navigate to="/dashboard" replace />
  if (loading) return null
  return user ? <Navigate to="/dashboard" replace /> : <>{children}</>
}

function App() {
  return (
    <ErrorBoundary>
      <Routes>
        {/* Public auth routes */}
        <Route path="/login" element={<PublicRoute><LoginPage /></PublicRoute>} />
        <Route path="/register" element={<PublicRoute><RegisterPage /></PublicRoute>} />

        {/* Protected app routes — PrivateRoute renders Layout which uses Outlet */}
        <Route element={<PrivateRoute />}>
          <Route path="/dashboard" element={<ErrorBoundary><DashboardPage /></ErrorBoundary>} />
          <Route path="/workspace/:workspaceId" element={<ErrorBoundary><WorkspacePage /></ErrorBoundary>} />
          <Route path="/workspace/:workspaceId/knowledge-graph" element={<ErrorBoundary><KnowledgeGraphPage /></ErrorBoundary>} />
          <Route path="/repositories" element={<ErrorBoundary><RepositoriesPage /></ErrorBoundary>} />
          <Route path="/repositories/:repositoryId" element={<ErrorBoundary><RepositoryDetailPage /></ErrorBoundary>} />
          <Route path="/desktop" element={<ErrorBoundary><DesktopPage /></ErrorBoundary>} />
          <Route path="/desktop/:clientId" element={<ErrorBoundary><DesktopDetailPage /></ErrorBoundary>} />
          <Route path="/settings" element={<ErrorBoundary><SettingsPage /></ErrorBoundary>} />
        </Route>

        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </ErrorBoundary>
  )
}

export default App
