import { defineStore } from 'pinia'
import { api, setCsrfToken } from '@/api/http'
import type { AuthSession, UserPublic } from '@/api/types'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as UserPublic | null,
    csrfToken: '',
    session: null as AuthSession['session'] | null,
    initialized: false,
    initializing: false,
  }),
  getters: {
    isAuthenticated: (state) => !!state.user,
    stepUpActive: (state) =>
      !!state.session?.step_up_until && new Date(state.session.step_up_until).getTime() > Date.now(),
  },
  actions: {
    applySession(session: AuthSession) {
      this.user = session.user
      this.csrfToken = session.csrf_token
      this.session = session.session
      setCsrfToken(session.csrf_token)
    },
    clear() {
      this.user = null
      this.csrfToken = ''
      this.session = null
      setCsrfToken('')
    },
    async init(force = false) {
      if (this.initialized && !force) return
      if (this.initializing) return
      this.initializing = true
      try {
        const session = await api<AuthSession>('/auth/me')
        this.applySession(session)
      } catch {
        this.clear()
      } finally {
        this.initialized = true
        this.initializing = false
      }
    },
    async login(email: string, password: string) {
      return api<{ mfa_required: boolean; expires_in: number }>('/auth/login', {
        method: 'POST',
        body: { email, password },
      })
    },
    async verifyTotp(code: string) {
      const session = await api<AuthSession>('/auth/totp/verify', {
        method: 'POST',
        body: { code },
      })
      this.applySession(session)
      return session
    },
    async stepUp(password: string, code: string) {
      const result = await api<{ step_up_until: string }>('/auth/step-up', {
        method: 'POST',
        body: { password, code },
      })
      if (this.session) this.session.step_up_until = result.step_up_until
      return result
    },
    async logout() {
      try {
        await api<void>('/auth/logout', { method: 'POST' })
      } finally {
        this.clear()
      }
    },
    async refreshMe() {
      const session = await api<AuthSession>('/auth/me')
      this.applySession(session)
    },
  },
})
