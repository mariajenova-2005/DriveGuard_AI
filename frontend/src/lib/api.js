import axios from 'axios'
// Backend address. Empty = same server (local use). On Vercel set VITE_API_URL=https://your-backend.example.com
export const API = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '')
axios.defaults.baseURL = API
export { LOCAL } from './local'
export const wsUrl = () => {
  if (API) return API.replace(/^http/, 'ws') + '/ws'
  return `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`
}
