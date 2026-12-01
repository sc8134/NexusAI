/**
 * useAuth — dev stub.
 * Auth is disabled during development. Returns a static dev user.
 * Re-enable full implementation when infrastructure is ready.
 */
import React, { createContext, useContext } from 'react'
import type { User } from '../types'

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
  user: DEV_USER,
  loading: false,
  login: async () => {},
  register: async () => {},
  logout: async () => {},
  refreshUser: async () => {},
})

export function AuthProvider({ children }: { children: React.ReactNode }) {
  return (
    <AuthContext.Provider value={{
      user: DEV_USER,
      loading: false,
      login: async () => {},
      register: async () => {},
      logout: async () => {},
      refreshUser: async () => {},
    }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  return useContext(AuthContext)
}
