import axios from 'axios'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 10000,
})

export const getWebSocketBaseUrl = () => {
  return API_BASE_URL.replace(/^http/i, 'ws').replace(/\/+$/, '')
}

api.interceptors.request.use(
  (config) => {
    const token = sessionStorage.getItem('tracemind_access_token')

    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }

    return config
  },
  (error) => Promise.reject(error),
)

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const requestUrl = String(error.config?.url || '')
    const isLoginRequest = requestUrl.includes('/api/auth/login')

    if (status === 401 && !isLoginRequest) {
      sessionStorage.removeItem('tracemind_access_token')
      window.dispatchEvent(new Event('tracemind:unauthorized'))
    }

    return Promise.reject(error)
  },
)

export default api