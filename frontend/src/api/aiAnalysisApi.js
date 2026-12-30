import api from './api'

export const getApplicationAnalyses = async (applicationId) => {
  const response = await api.get(`/api/ai-analysis/${applicationId}`)
  return response.data
}

export const generateAIAnalysis = async (applicationId, options = {}) => {
  const params = {}

  if (options.environments) {
    params.environments = options.environments
  }

  if (options.windowHours !== undefined && options.windowHours !== null) {
    params.window_hours = options.windowHours
  }

  const response = await api.post(
    `/api/ai-analysis/${applicationId}/analyze`,
    {},
    {
      params,
      timeout: 300000,
    }
  )

  return response.data
}