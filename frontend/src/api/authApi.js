import api from './api'

export const login = async (email, password) => {
  const formData = new URLSearchParams()

  formData.append('username', email)
  formData.append('password', password)

  const response = await api.post('/api/auth/login', formData, {
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded',
    },
  })

  const token = response.data.access_token

  sessionStorage.setItem('tracemind_access_token', token)

  return response.data
}

export const logout = () => {
  sessionStorage.removeItem('tracemind_access_token')
}

export const isAuthenticated = () => {
  return Boolean(sessionStorage.getItem('tracemind_access_token'))
}

export const getCurrentUser = async () => {
  const response = await api.get('/api/auth/me')
  return response.data
}