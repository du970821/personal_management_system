import { defineStore } from 'pinia'
import { api, setCsrfToken } from '@/api/http'
import type {
  AuthSession,
  ChangePasswordResponse,
  LoginResponse,
  RegisterResponse,
  StepUpResponse,
  UserPublic,
} from '@/api/types'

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
    async login(email: string, password: string): Promise<LoginResponse> {
      return api<LoginResponse>('/auth/login', {
        method: 'POST',
        body: { email, password },
      })
    },
    async register(email: string, password: string): Promise<RegisterResponse> {
      return api<RegisterResponse>('/auth/register', {
        method: 'POST',
        body: { email, password },
      })
    },
    async changePassword(currentPassword: string, newPassword: string): Promise<ChangePasswordResponse> {
      return api<ChangePasswordResponse>('/auth/change-password', {
        method: 'POST',
        body: { current_password: currentPassword, new_password: newPassword },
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
    async stepUp(password: string, code?: string): Promise<StepUpResponse> {
      const body: { password: string; code?: string } = { password }
      if (code) body.code = code
      const result = await api<StepUpResponse>('/auth/step-up', {
        method: 'POST',
        body,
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
