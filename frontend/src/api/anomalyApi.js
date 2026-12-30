import api from './api'

export const getApplicationAnomalies = async (applicationId) => {
  const response = await api.get(`/api/anomalies/${applicationId}`)
  return response.data
}

export const detectApplicationAnomalies = async (applicationId) => {
  const response = await api.post(
    `/api/anomalies/${applicationId}/detect`
  )

  return response.data
}