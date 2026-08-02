import React from 'react'
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'react-hot-toast'
import { useAuthStore } from './store/auth'

// Auth
import { LoginPage } from './pages/auth/LoginPage'
import { OnboardingPage } from './pages/auth/OnboardingPage'

// Candidate
import { DashboardPage } from './pages/candidate/DashboardPage'
import { MatchFeedPage } from './pages/candidate/MatchFeedPage'
import { TrackerPage } from './pages/candidate/TrackerPage'
import { ProfilePage } from './pages/candidate/ProfilePage'
import { BillingPage } from './pages/candidate/BillingPage'
import { SettingsPage } from './pages/candidate/SettingsPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
      refetchOnWindowFocus: false,
    },
  },
})

// ── Route guard — identical pattern to Enterprise ─────────────────────────────
const RequireAuth: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated } = useAuthStore()
  const location = useLocation()
  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }
  return <>{children}</>
}

const HomeRedirect: React.FC = () => {
  const { isAuthenticated } = useAuthStore()
  if (!isAuthenticated) return <Navigate to="/login" replace />
  return <Navigate to="/dashboard" replace />
}

// ── App ───────────────────────────────────────────────────────────────────────
export const App: React.FC = () => {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          {/* Public */}
          <Route path="/login"      element={<LoginPage />} />
          <Route path="/onboarding" element={<OnboardingPage />} />
          <Route path="/"           element={<HomeRedirect />} />

          {/* Protected — candidate routes */}
          <Route path="/dashboard" element={<RequireAuth><DashboardPage /></RequireAuth>} />
          <Route path="/matches"   element={<RequireAuth><MatchFeedPage /></RequireAuth>} />
          <Route path="/tracker"   element={<RequireAuth><TrackerPage /></RequireAuth>} />
          <Route path="/profile"   element={<RequireAuth><ProfilePage /></RequireAuth>} />
          <Route path="/billing"   element={<RequireAuth><BillingPage /></RequireAuth>} />
          <Route path="/settings"  element={<RequireAuth><SettingsPage /></RequireAuth>} />

          {/* Fallback */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>

      {/* Identical toaster config to Enterprise */}
      <Toaster
        position="top-right"
        toastOptions={{
          duration: 4000,
          style: { fontSize: '13px', fontFamily: 'Inter, sans-serif' },
          success: { iconTheme: { primary: '#10b981', secondary: '#fff' } },
          error:   { iconTheme: { primary: '#ef4444', secondary: '#fff' } },
        }}
      />
    </QueryClientProvider>
  )
}
