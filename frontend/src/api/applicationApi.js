
import api from './api'

// Fetch applications belonging to the logged-in user
export const getApplications = async () => {
  const response = await api.get('/api/applications/')
  return response.data
}

// Create a new application
export const createApplication = async (applicationData) => {
  const response = await api.post('/api/applications/', applicationData)
  return response.data
}

// Regenerate an application's API key
export const regenerateApplicationApiKey = async (applicationId) => {
  const response = await api.post(
    `/api/applications/${applicationId}/api-key/regenerate`
  )
  return response.data
}

// Revoke an application's API key
export const revokeApplicationApiKey = async (applicationId) => {
  const response = await api.post(
    `/api/applications/${applicationId}/api-key/revoke`
  )
  return response.data
}
