import request from './request'

export const mossLiveApi = {
  config: () => request.get('/ai/moss-live/config'),
  testConnection: (data) => request.post('/ai/moss-live/test-connection', data, { timeout: 30000 }),
  toolTest: (data) => request.post('/ai/moss-live/tool-test', data, { timeout: 0 }),
  wsUrl: (params = {}) => {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const q = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
    })
    return `${proto}//${window.location.host}/api/ai/moss-live/ws?${q.toString()}`
  },
}
