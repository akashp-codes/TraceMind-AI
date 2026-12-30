import api from './api'

export const getApplicationLogs = async (applicationId) => {
  const response = await api.get(`/api/logs/${applicationId}`)
  return response.data
}

export const uploadLogFile = async (
  applicationId,
  file,
  onUploadProgress,
  environment = '',
) => {
  const formData = new FormData()
  formData.append('file', file)
  if (environment) {
    formData.append('environment', environment)
  }

  const response = await api.post(
    `/api/logs/upload/${applicationId}`,
    formData,
    {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      timeout: 60000,
      onUploadProgress,
    }
  )

  return response.data
}
