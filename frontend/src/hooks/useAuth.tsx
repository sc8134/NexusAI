/**
 * useAuth — dual mode.
 *
 * VITE_DEV_MODE=true: returns a static dev user, skips all API calls.
 * Otherwise: full JWT flow (login, register, refresh, logout).
 */
import React, { createContext, useContext, useState, useEffect, useCallback } from 'react'
import type { User } from '../types'

const IS_DEV_MODE = import.meta.env.VITE_DEV_MODE === 'true'

const DEV_USER: User = {
  id: 'dev-user',
  email: 'dev@nexusai.local',
  full_name: 'Dev User',
  avatar_url: null,
  last_login_at: null,
  role: 'admin',
  is_active: true,
  is_verified: true,
  created_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
}

interface AuthContextType {
  user: User | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  register: (email: string, password: string, fullName?: string) => Promise<void>
  logout: () => Promise<void>
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextType>({
  user: IS_DEV_MODE ? DEV_USER : null,
  loading: false,
  login: async () => {},
  register: async () => {},
  logout: async () => {},
  refreshUser: async () => {},
})

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(IS_DEV_MODE ? DEV_USER : null)
  const [loading, setLoading] = useState(!IS_DEV_MODE)

  const refreshUser = useCallback(async () => {
    if (IS_DEV_MODE) {
      setUser(DEV_USER)
      return
    }
    try {
      const token = localStorage.getItem('access_token')
      if (!token) {
        setUser(null)
        return
      }
      const res = await fetch('/api/v1/auth/me', {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (res.ok) {
        const data = await res.json()
        setUser(data as User)
      } else {
        setUser(null)
        localStorage.removeItem('access_token')
      }
    } catch {
      setUser(null)
    }
  }, [])

  useEffect(() => {
    if (!IS_DEV_MODE) {
      refreshUser().finally(() => setLoading(false))
    }
  }, [refreshUser])

  const login = useCallback(async (email: string, password: string) => {
    if (IS_DEV_MODE) {
      setUser(DEV_USER)
      return
    }
    const res = await fetch('/api/v1/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw Object.assign(new Error('Login failed'), { response: { data: err } })
    }
    const data = await res.json()
    if (data.access_token) {
      localStorage.setItem('access_token', data.access_token)
    }
    if (data.user) {
      setUser(data.user as User)
    } else {
      await refreshUser()
    }
  }, [refreshUser])

  const register = useCallback(async (email: string, password: string, fullName?: string) => {
    if (IS_DEV_MODE) {
      setUser(DEV_USER)
      return
    }
    const res = await fetch('/api/v1/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, full_name: fullName }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw Object.assign(new Error('Registration failed'), { response: { data: err } })
    }
    const data = await res.json()
    if (data.access_token) {
      localStorage.setItem('access_token', data.access_token)
    }
    if (data.user) {
      setUser(data.user as User)
    } else {
      await refreshUser()
    }
  }, [refreshUser])

  const logout = useCallback(async () => {
    if (IS_DEV_MODE) return
    try {
      const token = localStorage.getItem('access_token')
      await fetch('/api/v1/auth/logout', {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
    } catch {
      // ignore
    } finally {
      localStorage.removeItem('access_token')
      setUser(null)
    }
  }, [])

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  return useContext(AuthContext)
}
