import { defineStore } from 'pinia'
import { api } from '@/api/http'

export const useNotificationsStore = defineStore('notifications', {
  state: () => ({
    unreadCount: 0,
    timer: null as number | null,
  }),
  actions: {
    async refreshUnread() {
      try {
        const data = await api<{ count: number }>('/notifications/unread-count')
        this.unreadCount = data.count
      } catch {
        this.unreadCount = 0
      }
    },
    startPolling() {
      if (this.timer !== null) return
      void this.refreshUnread()
      this.timer = window.setInterval(() => void this.refreshUnread(), 60000)
    },
    stopPolling() {
      if (this.timer !== null) {
        window.clearInterval(this.timer)
        this.timer = null
      }
    },
    reset() {
      this.stopPolling()
      this.unreadCount = 0
    },
  },
})
