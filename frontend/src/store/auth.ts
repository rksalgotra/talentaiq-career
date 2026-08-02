import { create } from 'zustand'
import { persist } from 'zustand/middleware'

interface Candidate {
  id: string
  supabase_uid: string
  first_name: string
  last_name: string
  email: string
  plan: string
  is_paused: boolean
}

interface AuthState {
  candidate: Candidate | null
  token: string | null
  isAuthenticated: boolean
  setAuth: (candidate: Candidate, token: string) => void
  clearAuth: () => void
  setPaused: (paused: boolean) => void
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      candidate: null,
      token: null,
      isAuthenticated: false,

      setAuth: (candidate, token) =>
        set({ candidate, token, isAuthenticated: true }),

      clearAuth: () =>
        set({ candidate: null, token: null, isAuthenticated: false }),

      setPaused: (paused) =>
        set((state) => ({
          candidate: state.candidate
            ? { ...state.candidate, is_paused: paused }
            : null,
        })),
    }),
    { name: 'talentaiq-career-auth' }
  )
)
