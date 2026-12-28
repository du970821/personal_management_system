import { defineStore } from 'pinia'
import { api, errorMessage } from '@/api/http'
import type { Dashboard } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { computeBadges, type BadgeCounts } from '@/utils/dashboard'

const CACHE_TTL = 30_000

export const useDashboardStore = defineStore('dashboard', {
  state: () => ({
    data: null as Dashboard | null,
    loading: false,
    error: '',
    fetchedAt: 0,
    ownerId: null as string | null,
    seq: 0,
  }),
  getters: {
    badges(state): BadgeCounts {
      return computeBadges(state.data)
    },
  },
  actions: {
    syncOwner() {
      const auth = useAuthStore()
      const current = auth.user?.id || null
      if (this.ownerId !== current) {
        this.reset()
        this.ownerId = current
      }
    },
    async ensureFresh(maxAgeMs = CACHE_TTL, force = false) {
      this.syncOwner()
      if (!this.ownerId) return
      if (!force && this.data && Date.now() - this.fetchedAt < maxAgeMs) return
      if (!force && this.loading) return
      await this.fetchData()
    },
    async refresh(force = false) {
      return this.ensureFresh(CACHE_TTL, force)
    },
    async fetchData() {
      this.syncOwner()
      if (!this.ownerId) return
      const currentSeq = ++this.seq
      this.loading = true
      try {
        const data = await api<Dashboard>('/dashboard?days=30')
        if (currentSeq !== this.seq) return
        this.data = data
        this.error = ''
        this.fetchedAt = Date.now()
      } catch (err) {
        if (currentSeq !== this.seq) return
        this.error = errorMessage(err)
      } finally {
        if (currentSeq === this.seq) this.loading = false
      }
    },
    invalidate() {
      this.fetchedAt = 0
    },
    removeUpcoming(type: string, id: string) {
      if (!this.data) return
      this.data = {
        ...this.data,
        upcoming: this.data.upcoming.filter((item) => !(item.type === type && item.id === id)),
      }
    },
    decrementOpenTodos() {
      if (!this.data) return
      const current = this.data.counts?.open_todos ?? 0
      this.data = {
        ...this.data,
        counts: { ...this.data.counts, open_todos: Math.max(0, current - 1) },
      }
    },
    reset() {
      this.seq += 1
      this.data = null
      this.error = ''
      this.fetchedAt = 0
      this.loading = false
      this.ownerId = null
    },
  },
})
