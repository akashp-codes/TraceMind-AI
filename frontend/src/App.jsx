
import { useState, useEffect, useCallback, useRef } from 'react'
import {
  Activity,
  LayoutDashboard,
  AppWindow,
  FileText,
  AlertTriangle,
  BrainCircuit,
  Settings,
  Search,
  Bell,
  Menu,
  Server,
  CircleCheck,
  Clock,
  TrendingUp,
  RefreshCw,
  Upload,
   Plus,
  X,
  LogOut,
} from 'lucide-react'

import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'

import api, { getWebSocketBaseUrl } from './api/api'
import {
  getApplications,
  createApplication,
  regenerateApplicationApiKey,
} from './api/applicationApi'
import { getApplicationLogs, uploadLogFile } from './api/logApi'
import {
  detectApplicationAnomalies,
  getApplicationAnomalies,
} from './api/anomalyApi'
import {
  generateAIAnalysis,
  getApplicationAnalyses,
} from './api/aiAnalysisApi'

const chartData = [
  { time: '09:00', logs: 120 },
  { time: '10:00', logs: 180 },
  { time: '11:00', logs: 150 },
  { time: '12:00', logs: 260 },
  { time: '13:00', logs: 210 },
  { time: '14:00', logs: 340 },
  { time: '15:00', logs: 280 },
]

const ALLOWED_LOG_EXTENSIONS = ['.txt', '.log', '.csv', '.json', '.jsonl', '.ndjson']
const MAX_UPLOAD_SIZE_BYTES = 2 * 1024 * 1024 // 2 MB

const copyTextToClipboard = async (text) => {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text)
    return
  }

  // Fallback for non-secure contexts or restricted clipboard permissions
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.top = '-9999px'
  textarea.style.left = '-9999px'
  document.body.appendChild(textarea)
  textarea.focus()
  textarea.select()

  try {
    const ok = document.execCommand('copy')
    if (!ok) {
      throw new Error('Clipboard copy command was rejected.')
    }
  } finally {
    document.body.removeChild(textarea)
  }
}

const AI_ENVIRONMENT_OPTIONS = [
  { value: 'production', label: 'Production' },
  { value: 'development', label: 'Development' },
  { value: 'testing', label: 'Testing' },
  { value: 'unknown', label: 'Unknown' },
]

const AI_TIME_RANGE_OPTIONS = [
  { value: '1', label: 'Last 1 hour' },
  { value: '6', label: 'Last 6 hours' },
  { value: '24', label: 'Last 24 hours' },
  { value: '168', label: 'Last 7 days' },
  { value: '0', label: 'All time' },
]

const formatTimeRangeLabel = (hours) => {
  const value = String(hours ?? '')
  const match = AI_TIME_RANGE_OPTIONS.find((option) => option.value === value)
  if (match) return match.label
  return Number(hours) === 0 ? 'All time' : `Last ${hours} hours`
}

const navigation = [
  { name: 'Overview', icon: LayoutDashboard },
  { name: 'Applications', icon: AppWindow },
  { name: 'Log Explorer', icon: FileText },
  { name: 'Anomalies', icon: AlertTriangle },
  { name: 'AI Analysis', icon: BrainCircuit },
]

function App({ onLogout, user }) {
  const [activePage, setActivePage] = useState('Overview')
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [backendHealth, setBackendHealth] = useState('Checking')

  // Applications
  const [applications, setApplications] = useState([])
  const [loadingApplications, setLoadingApplications] = useState(false)
  const [applicationError, setApplicationError] = useState('')
  const [applicationSuccess, setApplicationSuccess] = useState('')
  const [addAppModalOpen, setAddAppModalOpen] = useState(false)
  const [newAppName, setNewAppName] = useState('')
  const [newAppDescription, setNewAppDescription] = useState('')
  const [creatingApplication, setCreatingApplication] = useState(false)
  const [createAppError, setCreateAppError] = useState('')

  // API Key Management
  const [newlyCreatedApiKey, setNewlyCreatedApiKey] = useState(null)
  const [regeneratingAppId, setRegeneratingAppId] = useState(null)
  const [apiKeyError, setApiKeyError] = useState('')
  const [copyStatus, setCopyStatus] = useState({
    state: 'idle',
    key: null,
    message: '',
  })
  const apiKeyInputRef = useRef(null)

  // Shared application selection (populated from authenticated user's apps)
  const [selectedApplicationId, setSelectedApplicationId] = useState('')

  // Logs
  const [logs, setLogs] = useState([])
  const [loadingLogs, setLoadingLogs] = useState(false)
  const [logError, setLogError] = useState('')
  const [logSearch, setLogSearch] = useState('')
  const [levelFilter, setLevelFilter] = useState('ALL')

  // WebSocket connection status
  const [wsStatus, setWsStatus] = useState('Disconnected')

  // Real-time anomaly notification
  const [liveAnomalyAlert, setLiveAnomalyAlert] = useState(null)

  // Anomalies
  const [anomalies, setAnomalies] = useState([])
  const [totalAnomalies, setTotalAnomalies] = useState(0)
  const [loadingAnomalies, setLoadingAnomalies] = useState(false)
  const [anomalyError, setAnomalyError] = useState('')
  const [anomalyHasRun, setAnomalyHasRun] = useState(false)

  // AI Analysis
  const [aiAnalysis, setAiAnalysis] = useState(null)
  const [loadingAI, setLoadingAI] = useState(false)
  const [aiError, setAiError] = useState('')
  const [aiHasRun, setAiHasRun] = useState(false)
  const [aiEnvironments, setAiEnvironments] = useState(['production', 'unknown'])
  const [aiWindowHours, setAiWindowHours] = useState('24')
  const [lastAiFilters, setLastAiFilters] = useState(null)

  // Log Upload
  const fileInputRef = useRef(null)
  const [uploadModalOpen, setUploadModalOpen] = useState(false)
  const [uploadApplicationId, setUploadApplicationId] = useState('')
  const [uploadEnvironment, setUploadEnvironment] = useState('')
  const [uploadFile, setUploadFile] = useState(null)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [uploadingLogs, setUploadingLogs] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [uploadReport, setUploadReport] = useState(null)

  const displayName = user?.username || user?.email || 'User'
  const displayEmail = user?.email || 'Authenticated User'
  const userInitial = String(displayName).trim().charAt(0).toUpperCase() || 'U'

  // Fetch applications
  const fetchApplications = useCallback(async () => {
    try {
      setLoadingApplications(true)
      setApplicationError('')

      const response = await getApplications()

      const list = Array.isArray(response)
        ? response
        : response?.value ?? response?.items ?? []

      setApplications(list)

      if (list.length > 0) {
        setSelectedApplicationId((currentId) => {
          const exists = list.some(
            (application) =>
              String(application.id) === String(currentId)
          )

          return exists ? currentId : String(list[0].id)
        })
      } else {
        setSelectedApplicationId('')
      }
    } catch (error) {
      console.error('Application API error:', error)

      setApplicationError(
        error.response?.data?.detail ||
        'Unable to load applications.'
      )
    } finally {
      setLoadingApplications(false)
    }
  }, [])

  // Fetch logs
  const fetchLogs = useCallback(async (applicationId) => {
    if (!applicationId) {
      setLogs([])
      setLogError('Select an application to view its logs.')
      return
    }

    try {
      setLoadingLogs(true)
      setLogError('')

      const data = await getApplicationLogs(applicationId)

      setLogs(Array.isArray(data) ? data : [])
    } catch (error) {
      console.error('Logs API error:', error)

      setLogError(
        error.response?.data?.detail ||
        'Unable to load logs. Check the backend connection.'
      )

      setLogs([])
    } finally {
      setLoadingLogs(false)
    }
  }, [])

  // Run anomaly detection
  const fetchAnomalies = useCallback(async (applicationId) => {
    if (!applicationId) {
      setAnomalies([])
      setTotalAnomalies(0)
      setAnomalyError('Select an application first.')
      return
    }

    try {
      setLoadingAnomalies(true)
      setAnomalyError('')

      const response = await detectApplicationAnomalies(applicationId)

      setAnomalies(
        Array.isArray(response.anomalies)
          ? response.anomalies
          : []
      )

      setTotalAnomalies(response.total_anomalies ?? 0)
      setAnomalyHasRun(true)
    } catch (error) {
      console.error('Anomaly API error:', error)

      setAnomalyError(
        error.response?.data?.detail ||
        'Unable to detect anomalies. Check the backend connection.'
      )

      setAnomalies([])
      setTotalAnomalies(0)
      setAnomalyHasRun(false)
    } finally {
      setLoadingAnomalies(false)
    }
  }, [])

  // Toggle environment selection for AI analysis
  const handleToggleAIEnvironment = (envValue) => {
    setAiError('')

    if (envValue === 'all') {
      setAiEnvironments(AI_ENVIRONMENT_OPTIONS.map((option) => option.value))
      return
    }

    setAiEnvironments((current) =>
      current.includes(envValue)
        ? current.filter((item) => item !== envValue)
        : [...current, envValue]
    )
  }

  // Generate AI root cause analysis
  const runAIAnalysis = useCallback(async (applicationId) => {
    if (!applicationId) {
      setAiError('Select an application first.')
      return
    }

    if (aiEnvironments.length === 0) {
      setAiError('Select at least one environment to analyze.')
      return
    }

    const isAllSelected =
      aiEnvironments.length === AI_ENVIRONMENT_OPTIONS.length
    const environmentsParam = isAllSelected
      ? 'all'
      : aiEnvironments.join(',')
    const windowHoursParam = Number(aiWindowHours)

    try {
      setLoadingAI(true)
      setAiError('')
      setAiHasRun(false)
      setAiAnalysis(null)

      const response = await generateAIAnalysis(applicationId, {
        environments: environmentsParam,
        windowHours: windowHoursParam,
      })

      setLastAiFilters({
        environments: [...aiEnvironments],
        environmentsParam,
        windowHours: windowHoursParam,
      })
      setAiAnalysis(response)
      setAiHasRun(true)
    } catch (error) {
      console.error('AI Analysis API error:', error)
      const detail = error.response?.data?.detail

      if (Array.isArray(detail)) {
        const message = detail
          .map((item) => item?.msg)
          .filter(Boolean)
          .join(' ')
        setAiError(message || 'Invalid AI analysis filter parameters.')
      } else {
        setAiError(
          detail ||
          error.message ||
          'Unable to generate AI analysis. Check the backend and Ollama.'
        )
      }

      setAiAnalysis(null)
      setAiHasRun(false)
    } finally {
      setLoadingAI(false)
    }
  }, [aiEnvironments, aiWindowHours])

  // Load applications and backend health on mount and when switching to data pages
  useEffect(() => {
    let cancelled = false

    const loadInitial = async () => {
      try {
        await api.get('/health')
        if (!cancelled) setBackendHealth('Healthy')
      } catch {
        if (!cancelled) setBackendHealth('Unavailable')
      }

      if (!cancelled) {
        await fetchApplications()
      }
    }

    const timer = setTimeout(loadInitial, 0)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [fetchApplications])

  // Load logs when Log Explorer is opened
  useEffect(() => {
    if (activePage !== 'Log Explorer' || !selectedApplicationId) return
    const timer = setTimeout(() => {
      fetchLogs(selectedApplicationId)
    }, 0)
    return () => clearTimeout(timer)
  }, [activePage, selectedApplicationId, fetchLogs])

  // Load persisted anomalies when Anomalies page opens
  useEffect(() => {
    if (activePage !== 'Anomalies' || !selectedApplicationId) return
    let cancelled = false
    getApplicationAnomalies(selectedApplicationId)
      .then((data) => {
        if (cancelled) return
        const items = Array.isArray(data?.anomalies) ? data.anomalies : []
        if (items.length > 0) {
          setAnomalies(items)
          setTotalAnomalies(data.total_anomalies ?? items.length)
          setAnomalyHasRun(true)
        }
      })
      .catch(() => {
        // Non-fatal: user can click Run Detection
      })
    return () => {
      cancelled = true
    }
  }, [activePage, selectedApplicationId])

  // Load most recent persisted AI analysis when AI Analysis page opens
  useEffect(() => {
    if (activePage !== 'AI Analysis' || !selectedApplicationId) return
    let cancelled = false
    getApplicationAnalyses(selectedApplicationId)
      .then((items) => {
        if (cancelled) return
        if (Array.isArray(items) && items.length > 0) {
          setAiAnalysis((current) =>
            current && String(current.application_id) === String(selectedApplicationId)
              ? current
              : items[0]
          )
          setAiHasRun(true)
        }
      })
      .catch(() => {
        // Non-fatal: user can click Generate AI Analysis
      })
    return () => {
      cancelled = true
    }
  }, [activePage, selectedApplicationId])

  // Connect to WebSocket for live log and anomaly updates
  useEffect(() => {
    if (activePage !== 'Log Explorer' || !selectedApplicationId) {
      return
    }

    let reconnectTimer
    let reconnectAttempts = 0
    let isActive = true
    let socket

    const connectWebSocket = () => {
      if (!isActive) return

      const token = sessionStorage.getItem('tracemind_access_token')
      if (!token) {
        setWsStatus('Disconnected')
        return
      }

      setWsStatus('Connecting')

      const wsBase = getWebSocketBaseUrl()
      socket = new WebSocket(
        `${wsBase}/ws/logs/${selectedApplicationId}?token=${encodeURIComponent(token)}`
      )

      socket.onopen = () => {
        reconnectAttempts = 0
        setWsStatus('Connected')
      }

      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data)

          // Handle real-time anomaly notifications
          if (message.type === 'anomaly_detected') {
            if (
              String(message.application_id) !==
              String(selectedApplicationId)
            ) {
              return
            }

            setLiveAnomalyAlert(message)

            const detectedAnomalies = Array.isArray(message.anomalies)
              ? message.anomalies
              : []

            setAnomalies(detectedAnomalies)

            setTotalAnomalies(
              message.total_anomalies ?? detectedAnomalies.length
            )

            setAnomalyHasRun(true)

            return
          }

          // Handle normal incoming logs
          const newLog = message

          if (!newLog.id) {
            console.warn('Unknown WebSocket message:', message)
            return
          }

          if (
            newLog.application_id !== undefined &&
            String(newLog.application_id) !== String(selectedApplicationId)
          ) {
            return
          }

          setLogs((previousLogs) => {
            if (previousLogs.some((log) => log.id === newLog.id)) {
              return previousLogs
            }

            return [newLog, ...previousLogs]
          })
        } catch (error) {
          console.error('WebSocket message error:', error)
        }
      }

      socket.onerror = (error) => {
        console.error('WebSocket error:', error)
      }

      socket.onclose = (event) => {
        if (!isActive) return

        setWsStatus('Disconnected')

        // Do not endlessly retry when rejected due to policy/auth violation
        if (event.code === 1008) {
          return
        }

        reconnectAttempts += 1

        const delay = Math.min(
          1000 * (2 ** (reconnectAttempts - 1)),
          10000
        )

        reconnectTimer = setTimeout(connectWebSocket, delay)
      }
    }

    const startTimer = setTimeout(connectWebSocket, 0)

    return () => {
      isActive = false
      clearTimeout(startTimer)
      clearTimeout(reconnectTimer)

      if (socket) {
        socket.close()
      }

      setWsStatus('Disconnected')
    }
  }, [activePage, selectedApplicationId])

  // Clear previous anomaly results when changing application
  const handleAnomalyApplicationChange = (applicationId) => {
    setSelectedApplicationId(applicationId)
    setAnomalies([])
    setTotalAnomalies(0)
    setAnomalyHasRun(false)
    setAnomalyError('')
    setLiveAnomalyAlert(null)
  }

  // Clear previous AI results when changing application
  const handleAIApplicationChange = (applicationId) => {
    setSelectedApplicationId(applicationId)
    setAiAnalysis(null)
    setAiError('')
    setAiHasRun(false)
  }

  // Open Add Application modal
  const openAddAppModal = () => {
    setNewAppName('')
    setNewAppDescription('')
    setCreateAppError('')
    setApplicationSuccess('')
    setAddAppModalOpen(true)
  }

  // Close Add Application modal
  const closeAddAppModal = () => {
    if (creatingApplication) return
    setAddAppModalOpen(false)
  }

  // Register a new application via existing backend endpoint
  const handleCreateApplication = async (event) => {
    event.preventDefault()

    const trimmedName = newAppName.trim()
    const trimmedDescription = newAppDescription.trim()

    if (!trimmedName) {
      setCreateAppError('Application name is required.')
      return
    }

    if (trimmedName.length < 2) {
      setCreateAppError('Application name must be at least 2 characters.')
      return
    }

    if (trimmedName.length > 150) {
      setCreateAppError('Application name must be 150 characters or fewer.')
      return
    }

    if (trimmedDescription.length > 500) {
      setCreateAppError('Description must be 500 characters or fewer.')
      return
    }

    try {
      setCreatingApplication(true)
      setCreateAppError('')
      setApplicationSuccess('')

     const created = await createApplication({
        name: trimmedName,
        description: trimmedDescription || null,
      })

      setApiKeyError('')
      setCopyStatus({ state: 'idle', key: null, message: '' })
      setNewlyCreatedApiKey({
        applicationId: created.id,
        applicationName: created.name,
        apiKey: created.api_key,
        action: 'created',
      })

      setAddAppModalOpen(false)
      setNewAppName('')
      setNewAppDescription('')
      await fetchApplications()
      setApplicationSuccess(
        `Application "${created.name}" registered successfully.`
      )
    } catch (error) {
      console.error('Create application API error:', error)
      const detail = error.response?.data?.detail

      if (Array.isArray(detail)) {
        const message = detail
          .map((item) => item?.msg)
          .filter(Boolean)
          .join(' ')
        setCreateAppError(message || 'Invalid application details.')
      } else {
        setCreateAppError(
          detail ||
          error.message ||
          'Unable to register application. Check the backend connection.'
        )
      }
    } finally {
      setCreatingApplication(false)
    }
  }

  // Regenerate an application's API key
  const handleRegenerateApiKey = async (application) => {
    const confirmed = window.confirm(
      `Regenerate the API key for "${application.name}"?\n\nAny existing API key for this application will stop working immediately.`
    )

    if (!confirmed) return

    setRegeneratingAppId(application.id)
    setApiKeyError('')
    setApplicationSuccess('')

    try {
      const result = await regenerateApplicationApiKey(application.id)

      if (!result?.api_key) {
        throw new Error('The server did not return a new API key.')
      }

      setCopyStatus({ state: 'idle', key: null, message: '' })
      setNewlyCreatedApiKey({
        applicationId: application.id,
        applicationName: application.name,
        apiKey: result.api_key,
        action: 'regenerated',
      })
    } catch (error) {
      console.error('Regenerate API key error:', error)
      setApiKeyError(
        error.response?.data?.detail ||
        error.message ||
        'Failed to regenerate API key.'
      )
    } finally {
      setRegeneratingAppId(null)
    }
  }

  // Copy API key to system clipboard with fallback and inline feedback
  const handleCopyApiKey = async () => {
    const currentKey = newlyCreatedApiKey?.apiKey
    if (!currentKey) return

    try {
      await copyTextToClipboard(currentKey)
      setCopyStatus({
        state: 'copied',
        key: currentKey,
        message: 'Copied Successfully',
      })
    } catch (error) {
      console.error('Clipboard copy failed:', error)
      if (apiKeyInputRef.current) {
        apiKeyInputRef.current.focus()
        apiKeyInputRef.current.select()
      }
      setCopyStatus({
        state: 'error',
        key: currentKey,
        message:
          'Unable to copy automatically. The key is selected above — press Ctrl+C (or Cmd+C) to copy it manually.',
      })
    }
  }

  // Close API key banner and clear copy state
  const handleDismissApiKeyBanner = () => {
    setNewlyCreatedApiKey(null)
    setCopyStatus({ state: 'idle', key: null, message: '' })
  }

  // Open Log Upload modal
  const openUploadModal = () => {
    const defaultAppId =
      selectedApplicationId ||
      (applications.length > 0 ? String(applications[0].id) : '')
    setUploadApplicationId(defaultAppId)
    setUploadEnvironment('')
    setUploadFile(null)
    setUploadProgress(0)
    setUploadError('')
    setUploadReport(null)
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
    setUploadModalOpen(true)
  }

  // Close Log Upload modal
  const closeUploadModal = () => {
    if (uploadingLogs) return
    setUploadModalOpen(false)
  }

  // Validate selected log file
  const handleUploadFileChange = (event) => {
    const file = event.target.files?.[0] || null
    setUploadError('')
    setUploadReport(null)
    setUploadProgress(0)

    if (!file) {
      setUploadFile(null)
      return
    }

    const lowerName = file.name.toLowerCase()
    const hasAllowedExt = ALLOWED_LOG_EXTENSIONS.some((ext) =>
      lowerName.endsWith(ext)
    )

    if (!hasAllowedExt) {
      setUploadFile(null)
      event.target.value = ''
      setUploadError(
        'Unsupported file type. Select a TXT, LOG, CSV, JSON, JSONL, or NDJSON file.'
      )
      return
    }

    if (file.size === 0) {
      setUploadFile(null)
      event.target.value = ''
      setUploadError('Selected file is empty.')
      return
    }

    if (file.size > MAX_UPLOAD_SIZE_BYTES) {
      setUploadFile(null)
      event.target.value = ''
      setUploadError('File size exceeds the 2 MB limit.')
      return
    }

    setUploadFile(file)
  }

  // Upload selected log file via backend API
  const handleLogUpload = async (event) => {
    event.preventDefault()

    if (!uploadApplicationId) {
      setUploadError('Select a target application.')
      return
    }

    if (!uploadFile) {
      setUploadError('Select a log file to upload.')
      return
    }

    try {
      setUploadingLogs(true)
      setUploadError('')
      setUploadReport(null)
      setUploadProgress(0)

      const report = await uploadLogFile(
        uploadApplicationId,
        uploadFile,
        (progressEvent) => {
          if (progressEvent.total) {
            const percent = Math.min(
              100,
              Math.round((progressEvent.loaded * 100) / progressEvent.total)
            )
            setUploadProgress(percent)
          }
        },
        uploadEnvironment,
      )

      setUploadProgress(100)
      setUploadReport(report)
      setUploadFile(null)
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }

      // Refresh Log Explorer automatically after successful upload
      if (String(uploadApplicationId) === String(selectedApplicationId)) {
        await fetchLogs(selectedApplicationId)
      } else {
        setSelectedApplicationId(String(uploadApplicationId))
        setLiveAnomalyAlert(null)
      }
    } catch (error) {
      console.error('Log upload API error:', error)
      setUploadProgress(0)

      const detail = error.response?.data?.detail

      if (detail && typeof detail === 'object') {
        if (detail.requires_field_mapping && Array.isArray(detail.available_fields)) {
          setUploadError(
            `${detail.message || 'Custom field mapping is required.'} Available fields: ${detail.available_fields.join(', ')}.`
          )
        } else {
          setUploadError(detail.message || 'Log file upload failed.')
          if (detail.invalid_records !== undefined || detail.status === 'failed') {
            setUploadReport({
              ...detail,
              status: detail.status || 'failed',
              successfully_parsed_records: detail.successfully_parsed_records ?? 0,
              complete_records: detail.complete_records ?? 0,
              partially_parsed_records: detail.partially_parsed_records ?? 0,
              saved_records: detail.saved_records ?? 0,
            })
          }
        }
      } else {
        setUploadError(
          detail ||
          error.message ||
          'Unable to upload log file. Check the backend connection.'
        )
      }
    } finally {
      setUploadingLogs(false)
    }
  }

  const formatFileSize = (bytes) => {
    if (bytes < 1024) return `${bytes} B`
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
  }

  const activeErrorLogCount = logs.filter((log) =>
    ['ERROR', 'CRITICAL'].includes(String(log.level ?? '').toUpperCase())
  ).length

  const stats = [
    {
      title: 'Applications',
      value: String(applications.length).padStart(2, '0'),
      change: applications.length === 0 ? 'Register an app to start' : 'Owned by your account',
      icon: Server,
      color: 'purple',
    },
    {
      title: 'Loaded Logs',
      value: String(logs.length),
      change: selectedApplicationId ? `App #${selectedApplicationId}` : 'Open Log Explorer',
      icon: FileText,
      color: 'blue',
    },
    {
      title: 'Active Errors',
      value: String(activeErrorLogCount),
      change: 'ERROR & CRITICAL logs',
      icon: AlertTriangle,
      color: 'red',
    },
    {
      title: 'Anomalies',
      value: String(totalAnomalies),
      change: anomalyHasRun ? 'Latest detection run' : 'Run detection to scan',
      icon: Activity,
      color: 'orange',
    },
  ]

  // Filter logs
  const filteredLogs = logs.filter((log) => {
    const matchesSearch = [
      log.message,
      log.source,
      log.level,
    ].some((value) =>
      String(value ?? '')
        .toLowerCase()
        .includes(logSearch.toLowerCase())
    )

    const matchesLevel =
      levelFilter === 'ALL' ||
      String(log.level ?? '').toUpperCase() === levelFilter

    return matchesSearch && matchesLevel
  })

  // Log severity styles
  const levelStyle = (level) => {
    switch (String(level ?? '').toUpperCase()) {
      case 'CRITICAL':
        return 'bg-red-500/20 text-red-300'
      case 'ERROR':
        return 'bg-red-500/10 text-red-400'
      case 'WARNING':
      case 'WARN':
        return 'bg-orange-500/10 text-orange-400'
      case 'INFO':
        return 'bg-blue-500/10 text-blue-400'
      case 'DEBUG':
      case 'TRACE':
        return 'bg-slate-700 text-slate-300'
      default:
        return 'bg-slate-700 text-slate-300'
    }
  }

  // Anomaly severity styles
  const anomalySeverityStyle = (severity) => {
    switch (String(severity ?? '').toUpperCase()) {
      case 'CRITICAL':
        return 'bg-red-500/20 text-red-300'
      case 'WARNING':
        return 'bg-orange-500/10 text-orange-400'
      default:
        return 'bg-slate-700 text-slate-300'
    }
  }

  const criticalAnomalies = anomalies.filter(
    (item) => String(item.severity).toUpperCase() === 'CRITICAL'
  ).length

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-20 flex w-64 flex-col border-r border-slate-800 bg-slate-900 transition-transform ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-20 items-center gap-3 border-b border-slate-800 px-6">
          <div className="rounded-xl bg-blue-600 p-2">
            <Activity size={25} />
          </div>

          <div>
            <h1 className="text-lg font-bold">TraceMind AI</h1>
            <p className="text-xs text-slate-400">
              Log Intelligence Platform
            </p>
          </div>
        </div>

        <div className="px-4 py-6">
          <p className="mb-4 px-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
            Main Menu
          </p>

          <nav className="space-y-2">
            {navigation.map((item) => {
              const Icon = item.icon

              return (
                <button
                  key={item.name}
                  onClick={() => setActivePage(item.name)}
                  className={`flex w-full items-center gap-3 rounded-lg px-3 py-3 text-sm transition ${
                    activePage === item.name
                      ? 'bg-blue-600 text-white'
                      : 'text-slate-400 hover:bg-slate-800 hover:text-white'
                  }`}
                >
                  <Icon size={19} />
                  {item.name}
                </button>
              )
            })}
          </nav>
        </div>

        <div className="mt-auto border-t border-slate-800 p-4">
          <button
            type="button"
            onClick={() => setActivePage('Settings')}
            className={`flex w-full items-center gap-3 rounded-lg px-3 py-3 text-sm transition ${
              activePage === 'Settings'
                ? 'bg-blue-600 text-white'
                : 'text-slate-400 hover:bg-slate-800 hover:text-white'
            }`}
          >
            <Settings size={19} />
            Settings
          </button>

          <div className="mt-4 rounded-lg bg-slate-800 p-3">
            <p className="text-sm font-medium">System Status</p>

            <div
              className={`mt-2 flex items-center gap-2 text-xs ${
                backendHealth === 'Healthy'
                  ? 'text-green-400'
                  : backendHealth === 'Unavailable'
                    ? 'text-red-400'
                    : 'text-yellow-400'
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  backendHealth === 'Healthy'
                    ? 'bg-green-400'
                    : backendHealth === 'Unavailable'
                      ? 'bg-red-400'
                      : 'animate-pulse bg-yellow-400'
                }`}
              />
              {backendHealth === 'Healthy'
                ? 'Backend Connected'
                : backendHealth === 'Unavailable'
                  ? 'Backend Unavailable'
                  : 'Checking Backend...'}
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main
        className={`min-h-screen transition-all ${
          sidebarOpen ? 'ml-64' : 'ml-0'
        }`}
      >

        {/* Header */}
        <header className="sticky top-0 z-10 flex h-20 items-center justify-between border-b border-slate-800 bg-slate-950/95 px-6 backdrop-blur">
          <div className="flex items-center gap-4">
            <button
              onClick={() => setSidebarOpen(!sidebarOpen)}
              className="rounded-lg p-2 text-slate-400 hover:bg-slate-800"
            >
              <Menu size={22} />
            </button>

            <div>
              <h2 className="text-xl font-semibold">{activePage}</h2>
              <p className="text-xs text-slate-500">
                TraceMind AI / {activePage}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <button className="rounded-lg p-2 text-slate-400 hover:bg-slate-800">
              <Search size={20} />
            </button>

            <button className="relative rounded-lg p-2 text-slate-400 hover:bg-slate-800">
              <Bell size={20} />
              <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-red-500" />
            </button>

            <div className="flex items-center gap-3 border-l border-slate-800 pl-4">
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-blue-600 font-semibold">
                {userInitial}
              </div>

              <div className="hidden sm:block">
                <p className="text-sm font-medium">{displayName}</p>
                <p className="text-xs text-slate-500">{displayEmail}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={onLogout}
              className="flex items-center gap-2 rounded-lg border border-red-800 px-3 py-2 text-sm text-red-400 hover:bg-red-950"
            >
              <LogOut size={16} />
              Logout
            </button>
          </div>
        </header>

        {/* Applications Page */}
        {activePage === 'Applications' && (
          <div className="space-y-6 p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-2xl font-bold">Applications</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Manage and monitor your registered applications.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={openAddAppModal}
                  className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-4 py-2 text-sm text-slate-100 hover:bg-slate-800"
                >
                  <Plus size={16} />
                  Add Application
                </button>

                <button
                  onClick={fetchApplications}
                  disabled={loadingApplications}
                  className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm hover:bg-blue-500 disabled:opacity-50"
                >
                  <RefreshCw size={16} />
                  Refresh
                </button>
              </div>
            </div>

            {applicationSuccess && (
              <div className="flex items-center justify-between gap-3 rounded-xl border border-green-500/30 bg-green-500/10 p-4 text-sm text-green-300">
                <div className="flex items-center gap-2">
                  <CircleCheck size={18} className="shrink-0 text-green-400" />
                  <span>{applicationSuccess}</span>
                </div>

                <button
                  type="button"
                  onClick={() => setApplicationSuccess('')}
                  className="rounded-lg border border-green-500/30 px-3 py-1 text-xs text-green-300 hover:bg-green-500/10"
                >
                  Dismiss
                </button>
              </div>
            )}

            {loadingApplications && (
              <p className="text-blue-400">Loading applications...</p>
            )}

            {applicationError && (
              <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-5 text-red-400">
                {applicationError}
              </div>
            )}
            {apiKeyError && (
              <div className="flex items-start justify-between gap-3 rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-400">
                <div className="flex items-start gap-2">
                  <AlertTriangle size={18} className="mt-0.5 shrink-0" />
                  <span>{apiKeyError}</span>
                </div>

                <button
                  type="button"
                  onClick={() => setApiKeyError('')}
                  className="rounded-lg border border-red-500/30 px-3 py-1 text-xs text-red-300 hover:bg-red-500/10"
                >
                  Dismiss
                </button>
              </div>
            )}

            {newlyCreatedApiKey && (
              <div className="rounded-xl border border-blue-500/30 bg-blue-500/10 p-5">
                <h3 className="text-lg font-semibold text-blue-300">
                  {newlyCreatedApiKey.action === 'regenerated'
                    ? 'API Key Regenerated Successfully'
                    : 'Application Created Successfully'}
                </h3>

                <p className="mt-2 text-sm text-slate-300">
                  {newlyCreatedApiKey.applicationName} (ID: {newlyCreatedApiKey.applicationId})
                </p>

                <p className="mt-3 text-sm text-slate-400">
                  {newlyCreatedApiKey.action === 'regenerated'
                    ? 'Your previous API key is now invalid. Save this new key securely — it is shown only once.'
                    : 'Your API key is shown only once. Copy and save it securely.'}
                </p>

                <input
                  ref={apiKeyInputRef}
                  type="text"
                  readOnly
                  value={newlyCreatedApiKey.apiKey}
                  aria-label="Generated API key"
                  onFocus={(event) => event.target.select()}
                  className="mt-3 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 font-mono text-sm text-green-300 outline-none focus:border-blue-500"
                />

                {copyStatus.state === 'error' &&
                  copyStatus.key === newlyCreatedApiKey.apiKey && (
                    <p className="mt-2 text-xs text-orange-300">
                      {copyStatus.message}
                    </p>
                  )}

                <div className="mt-4 flex flex-wrap gap-3">
                  <button
                    type="button"
                    onClick={handleCopyApiKey}
                    className={`rounded-lg px-4 py-2 text-sm text-white transition ${
                      copyStatus.state === 'copied' &&
                      copyStatus.key === newlyCreatedApiKey.apiKey
                        ? 'bg-green-600 hover:bg-green-500'
                        : 'bg-blue-600 hover:bg-blue-500'
                    }`}
                  >
                    {copyStatus.state === 'copied' &&
                    copyStatus.key === newlyCreatedApiKey.apiKey
                      ? 'Copied Successfully'
                      : 'Copy API Key'}
                  </button>

                  <button
                    type="button"
                    onClick={handleDismissApiKeyBanner}
                    className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
                  >
                    Close
                  </button>
                </div>
              </div>
            )}

            {!loadingApplications && !applicationError && (
              <>
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                  <p className="text-sm text-slate-400">
                    Total Applications
                  </p>
                  <h4 className="mt-3 text-3xl font-bold">
                    {applications.length}
                  </h4>
                </div>

                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                  {applications.map((application) => (
                    <div
                      key={application.id}
                      className="rounded-xl border border-slate-800 bg-slate-900 p-5"
                    >
                      <div className="flex items-center justify-between">
                        <div className="rounded-lg bg-blue-500/10 p-3 text-blue-400">
                          <Server size={22} />
                        </div>

                        <span className="rounded-full bg-green-500/10 px-3 py-1 text-xs text-green-400">
                          Registered
                        </span>
                      </div>

                      <h4 className="mt-5 text-lg font-semibold">
                        {application.name}
                      </h4>

                      <p className="mt-2 text-xs text-slate-500">
                        Application ID: {application.id}
                      </p>

                      <p className="mt-4 text-sm text-slate-400">
                        {application.description || 'No description available.'}
                      </p>

                      <div className="mt-5 border-t border-slate-800 pt-4">
                        <p className="text-xs text-slate-500">Created on</p>
                        <p className="mt-1 text-sm text-slate-300">
                          {application.created_at
                            ? new Date(application.created_at).toLocaleDateString()
                            : 'Not available'}
                        </p>
                                        </div>
                      <button
                        type="button"
                        onClick={() => handleRegenerateApiKey(application)}
                        disabled={regeneratingAppId !== null}
                        className="mt-4 w-full rounded-lg border border-blue-500/40 px-4 py-2 text-sm text-blue-400 hover:bg-blue-500/10 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {regeneratingAppId === application.id
                          ? 'Regenerating...'
                          : 'Regenerate API Key'}
                      </button>
                    </div>
                  ))}
                </div>
              </>
            )}

            {/* Add Application Modal */}
            {addAppModalOpen && (
              <div
                className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm"
                onClick={closeAddAppModal}
              >
                <div
                  className="w-full max-w-lg rounded-xl border border-slate-800 bg-slate-900 shadow-2xl"
                  onClick={(event) => event.stopPropagation()}
                  role="dialog"
                  aria-modal="true"
                  aria-labelledby="add-application-title"
                >
                  <div className="flex items-start justify-between border-b border-slate-800 p-5">
                    <div>
                      <h4 id="add-application-title" className="text-lg font-semibold">
                        Add Application
                      </h4>
                      <p className="mt-1 text-xs text-slate-400">
                        Register a new application to monitor logs, anomalies, and AI analysis.
                      </p>
                    </div>

                    <button
                      type="button"
                      onClick={closeAddAppModal}
                      disabled={creatingApplication}
                      aria-label="Close add application dialog"
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white disabled:opacity-50"
                    >
                      <X size={18} />
                    </button>
                  </div>

                  <form onSubmit={handleCreateApplication} className="space-y-5 p-5">
                    <div>
                      <label
                        htmlFor="new-application-name"
                        className="mb-2 block text-sm text-slate-300"
                      >
                        Application Name <span className="text-red-400">*</span>
                      </label>
                      <input
                        id="new-application-name"
                        type="text"
                        value={newAppName}
                        onChange={(event) => {
                          setNewAppName(event.target.value)
                          if (createAppError) setCreateAppError('')
                        }}
                        disabled={creatingApplication}
                        maxLength={150}
                        placeholder="e.g. Authentication Service"
                        autoFocus
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-2.5 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
                      />
                    </div>

                    <div>
                      <label
                        htmlFor="new-application-description"
                        className="mb-2 block text-sm text-slate-300"
                      >
                        Description <span className="text-xs text-slate-500">(optional)</span>
                      </label>
                      <textarea
                        id="new-application-description"
                        value={newAppDescription}
                        onChange={(event) => {
                          setNewAppDescription(event.target.value)
                          if (createAppError) setCreateAppError('')
                        }}
                        disabled={creatingApplication}
                        maxLength={500}
                        rows={3}
                        placeholder="Briefly describe this application..."
                        className="w-full resize-none rounded-lg border border-slate-700 bg-slate-950 px-4 py-2.5 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
                      />
                    </div>

                    {createAppError && (
                      <div className="flex items-start gap-2.5 rounded-lg border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-400">
                        <AlertTriangle size={18} className="mt-0.5 shrink-0" />
                        <p className="break-words">{createAppError}</p>
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-3 border-t border-slate-800 pt-4">
                      <button
                        type="button"
                        onClick={closeAddAppModal}
                        disabled={creatingApplication}
                        className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                      >
                        Cancel
                      </button>

                      <button
                        type="submit"
                        disabled={creatingApplication}
                        className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-500 disabled:opacity-50"
                      >
                        <Plus size={16} />
                        {creatingApplication ? 'Registering...' : 'Register Application'}
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Log Explorer Page */}
        {activePage === 'Log Explorer' && (
          <div className="space-y-6 p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-2xl font-bold">Log Explorer</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Search and inspect logs stored in your database.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm">
                  <span
                    className={`h-2 w-2 rounded-full ${
                      wsStatus === 'Connected'
                        ? 'bg-green-400'
                        : wsStatus === 'Connecting'
                          ? 'animate-pulse bg-yellow-400'
                          : 'bg-red-400'
                    }`}
                  />

                  <span
                    className={
                      wsStatus === 'Connected'
                        ? 'text-green-400'
                        : wsStatus === 'Connecting'
                          ? 'text-yellow-400'
                          : 'text-red-400'
                    }
                  >
                    {wsStatus}
                  </span>
                </div>

                <button
                  type="button"
                  onClick={openUploadModal}
                  className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-4 py-2 text-sm text-slate-100 hover:bg-slate-800"
                >
                  <Upload size={16} />
                  Upload Logs
                </button>

                <button
                  onClick={() => fetchLogs(selectedApplicationId)}
                  disabled={loadingLogs}
                  className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm hover:bg-blue-500 disabled:opacity-50"
                >
                  <RefreshCw size={16} />
                  Refresh
                </button>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                <p className="text-sm text-slate-400">Total Logs</p>
                <h4 className="mt-2 text-3xl font-bold">{logs.length}</h4>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                <p className="text-sm text-slate-400">Filtered Results</p>
                <h4 className="mt-2 text-3xl font-bold">
                  {filteredLogs.length}
                </h4>
              </div>
            </div>

            {/* Real-time Anomaly Notification */}
            {liveAnomalyAlert && (
              <div className="rounded-xl border border-orange-500/40 bg-orange-500/10 p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex items-start gap-3">
                    <div className="rounded-lg bg-orange-500/20 p-2 text-orange-400">
                      <AlertTriangle size={23} />
                    </div>

                    <div>
                      <h4 className="font-semibold text-orange-300">
                        New Anomaly Detected!
                      </h4>

                      <p className="mt-1 text-sm text-slate-300">
                        Real-time anomaly notification received from the backend.
                      </p>

                      <p className="mt-2 text-sm text-slate-400">
                        Total anomalies: {liveAnomalyAlert.total_anomalies ?? 0}
                      </p>

                      {liveAnomalyAlert.anomalies?.length > 0 && (
                        <p className="mt-1 text-sm text-slate-400">
                          Latest severity:{' '}
                          <span className="font-semibold text-orange-300">
                            {liveAnomalyAlert.anomalies[0].severity}
                          </span>
                        </p>
                      )}
                    </div>
                  </div>

                  <button
                    onClick={() => setLiveAnomalyAlert(null)}
                    className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            )}

            <div className="flex flex-col gap-3 sm:flex-row">
              <select
                value={selectedApplicationId}
                onChange={(event) => {
                  setSelectedApplicationId(event.target.value)
                  setLiveAnomalyAlert(null)
                }}
                disabled={applications.length === 0}
                className="rounded-lg border border-slate-700 bg-slate-900 px-4 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
              >
                {applications.length > 0 ? (
                  applications.map((application) => (
                    <option key={application.id} value={application.id}>
                      {application.name}
                    </option>
                  ))
                ) : (
                  <option value="">No applications registered</option>
                )}
              </select>

              <input
                type="text"
                value={logSearch}
                onChange={(event) => setLogSearch(event.target.value)}
                placeholder="Search message, source or level..."
                className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-900 px-4 py-3 text-sm outline-none focus:border-blue-500"
              />

              <select
                value={levelFilter}
                onChange={(event) => setLevelFilter(event.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-4 py-3 text-sm outline-none focus:border-blue-500"
              >
                <option value="ALL">All Levels</option>
                <option value="CRITICAL">Critical</option>
                <option value="ERROR">Error</option>
                <option value="WARNING">Warning</option>
                <option value="INFO">Info</option>
                <option value="DEBUG">Debug</option>
                <option value="TRACE">Trace</option>
              </select>
            </div>

            {loadingLogs && (
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-6 text-blue-400">
                Loading logs...
              </div>
            )}

            {logError && (
              <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-5">
                <p className="text-sm text-red-400">{logError}</p>

                <button
                  onClick={() => fetchLogs(selectedApplicationId)}
                  className="mt-3 text-sm text-blue-400"
                >
                  Try again
                </button>
              </div>
            )}

            {!loadingLogs && !logError && (
              <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900">
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[800px] text-left text-sm">
                    <thead className="border-b border-slate-800 bg-slate-800/50 text-xs uppercase text-slate-400">
                      <tr>
                        <th className="px-5 py-4">Timestamp</th>
                        <th className="px-5 py-4">Level</th>
                        <th className="px-5 py-4">Source</th>
                        <th className="px-5 py-4">Message</th>
                      </tr>
                    </thead>

                    <tbody className="divide-y divide-slate-800">
                      {filteredLogs.map((log) => (
                        <tr key={log.id} className="hover:bg-slate-800/40">
                          <td className="whitespace-nowrap px-5 py-4 text-xs text-slate-400">
                            {log.timestamp
                              ? new Date(log.timestamp).toLocaleString()
                              : 'Not available'}
                          </td>

                          <td className="px-5 py-4">
                            <span
                              className={`rounded-md px-2 py-1 text-xs font-semibold ${levelStyle(log.level)}`}
                            >
                              {log.level || 'UNKNOWN'}
                            </span>
                          </td>

                          <td className="px-5 py-4 text-slate-300">
                            {log.source || 'Unknown'}
                          </td>

                          <td className="max-w-md px-5 py-4 text-slate-300">
                            <p className="whitespace-normal break-words">
                              {log.message}
                            </p>
                          </td>
                        </tr>
                      ))}

                      {filteredLogs.length === 0 && (
                        <tr>
                          <td
                            colSpan="4"
                            className="px-5 py-10 text-center text-slate-500"
                          >
                            No matching logs found.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Upload Logs Modal */}
            {uploadModalOpen && (
              <div
                className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm"
                onClick={closeUploadModal}
              >
                <div
                  className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-xl border border-slate-800 bg-slate-900 shadow-2xl"
                  onClick={(event) => event.stopPropagation()}
                  role="dialog"
                  aria-modal="true"
                  aria-labelledby="upload-logs-title"
                >
                  <div className="flex items-start justify-between border-b border-slate-800 p-5">
                    <div>
                      <h4 id="upload-logs-title" className="text-lg font-semibold">
                        Upload Logs
                      </h4>
                      <p className="mt-1 text-xs text-slate-400">
                        Supported formats: TXT, LOG, CSV, JSON, JSONL, and NDJSON (max 2 MB, UTF-8).
                      </p>
                    </div>

                    <button
                      type="button"
                      onClick={closeUploadModal}
                      disabled={uploadingLogs}
                      aria-label="Close upload dialog"
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white disabled:opacity-50"
                    >
                      <X size={18} />
                    </button>
                  </div>

                  <form onSubmit={handleLogUpload} className="space-y-5 p-5">
                    {/* Target Application */}
                    <div>
                      <label
                        htmlFor="upload-target-app"
                        className="mb-2 block text-sm text-slate-300"
                      >
                        Target Application
                      </label>
                      <select
                        id="upload-target-app"
                        value={uploadApplicationId}
                        onChange={(event) => {
                          setUploadApplicationId(event.target.value)
                          setUploadError('')
                          setUploadReport(null)
                        }}
                        disabled={uploadingLogs || applications.length === 0}
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-2.5 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
                      >
                        {applications.length > 0 ? (
                          applications.map((application) => (
                            <option key={application.id} value={application.id}>
                              {application.name} (ID: {application.id})
                            </option>
                          ))
                        ) : (
                          <option value="">No applications registered</option>
                        )}
                      </select>
                    </div>

                    {/* Optional Environment Tag */}
                    <div>
                      <label
                        htmlFor="upload-environment"
                        className="mb-2 block text-sm text-slate-300"
                      >
                        Environment <span className="text-xs text-slate-500">(optional)</span>
                      </label>
                      <select
                        id="upload-environment"
                        value={uploadEnvironment}
                        onChange={(event) => {
                          setUploadEnvironment(event.target.value)
                          setUploadError('')
                        }}
                        disabled={uploadingLogs}
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-2.5 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
                      >
                        <option value="">Unspecified (saved as unknown)</option>
                        <option value="production">Production</option>
                        <option value="development">Development</option>
                        <option value="testing">Testing</option>
                        <option value="unknown">Unknown</option>
                      </select>
                    </div>

                    {/* File Input */}
                    <div>
                      <label
                        htmlFor="upload-log-file"
                        className="mb-2 block text-sm text-slate-300"
                      >
                        Log File
                      </label>
                      <input
                        ref={fileInputRef}
                        id="upload-log-file"
                        type="file"
                        accept=".txt,.log,.csv,.json,.jsonl,.ndjson"
                        onChange={handleUploadFileChange}
                        disabled={uploadingLogs}
                        className="block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-300 file:mr-4 file:rounded-md file:border-0 file:bg-blue-600 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:file:bg-blue-500 disabled:opacity-50"
                      />

                      {uploadFile && (
                        <div className="mt-2 flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs text-slate-300">
                          <span className="truncate font-medium">
                            {uploadFile.name}
                          </span>
                          <span className="ml-3 shrink-0 text-slate-400">
                            {formatFileSize(uploadFile.size)}
                          </span>
                        </div>
                      )}
                    </div>

                    {/* Upload Progress */}
                    {uploadingLogs && (
                      <div className="space-y-2 rounded-lg border border-blue-500/30 bg-blue-500/10 p-4">
                        <div className="flex items-center justify-between text-xs text-blue-300">
                          <span>
                            {uploadProgress < 100
                              ? 'Uploading file...'
                              : 'Processing and saving logs...'}
                          </span>
                          <span className="font-semibold">{uploadProgress}%</span>
                        </div>
                        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                          <div
                            className="h-full rounded-full bg-blue-500 transition-all duration-200"
                            style={{ width: `${uploadProgress}%` }}
                          />
                        </div>
                      </div>
                    )}

                    {/* Error Message */}
                    {uploadError && (
                      <div className="flex items-start gap-2.5 rounded-lg border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-400">
                        <AlertTriangle size={18} className="mt-0.5 shrink-0" />
                        <p className="break-words">{uploadError}</p>
                      </div>
                    )}

                    {/* Backend Upload Summary */}
                    {uploadReport && (
                      <div
                        className={`space-y-4 rounded-lg border p-4 ${
                          uploadReport.status === 'success'
                            ? 'border-green-500/30 bg-green-500/10'
                            : uploadReport.status === 'partial_success'
                              ? 'border-orange-500/30 bg-orange-500/10'
                              : 'border-red-500/30 bg-red-500/10'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            {uploadReport.status === 'success' ? (
                              <CircleCheck size={18} className="text-green-400" />
                            ) : (
                              <AlertTriangle
                                size={18}
                                className={
                                  uploadReport.status === 'partial_success'
                                    ? 'text-orange-400'
                                    : 'text-red-400'
                                }
                              />
                            )}
                            <span
                              className={`text-sm font-semibold ${
                                uploadReport.status === 'success'
                                  ? 'text-green-300'
                                  : uploadReport.status === 'partial_success'
                                    ? 'text-orange-300'
                                    : 'text-red-300'
                              }`}
                            >
                              {uploadReport.status === 'success'
                                ? 'Upload Successful'
                                : uploadReport.status === 'partial_success'
                                  ? 'Partial Success'
                                  : 'Upload Failed'}
                            </span>
                          </div>

                          {uploadReport.detected_format && (
                            <span className="rounded-md bg-slate-800 px-2 py-0.5 text-xs font-semibold uppercase text-slate-300">
                              {uploadReport.detected_format}
                            </span>
                          )}
                        </div>

                        {uploadReport.message && (
                          <p className="text-xs text-slate-300">
                            {uploadReport.message}
                          </p>
                        )}

                        {uploadReport.filename && (
                          <p className="text-xs text-slate-400">
                            File: <span className="text-slate-200">{uploadReport.filename}</span>
                            {uploadReport.detected_pattern_or_mapping?.pattern_name && (
                              <>
                                {' '}· Pattern:{' '}
                                <span className="text-slate-200">
                                  {uploadReport.detected_pattern_or_mapping.pattern_name}
                                </span>
                              </>
                            )}
                          </p>
                        )}

                        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                            <p className="text-[11px] uppercase text-slate-500">Total</p>
                            <p className="mt-1 text-lg font-bold text-slate-100">
                              {uploadReport.total_records ?? 0}
                            </p>
                          </div>

                          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                            <p className="text-[11px] uppercase text-slate-500">Successful</p>
                            <p className="mt-1 text-lg font-bold text-green-400">
                              {uploadReport.saved_records ??
                                uploadReport.successfully_parsed_records ??
                                0}
                            </p>
                          </div>

                          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                            <p className="text-[11px] uppercase text-slate-500">Partial</p>
                            <p className="mt-1 text-lg font-bold text-orange-400">
                              {uploadReport.partially_parsed_records ?? 0}
                            </p>
                          </div>

                          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                            <p className="text-[11px] uppercase text-slate-500">Invalid</p>
                            <p className="mt-1 text-lg font-bold text-red-400">
                              {uploadReport.invalid_records ?? 0}
                            </p>
                          </div>
                        </div>

                        {Array.isArray(uploadReport.parsing_errors) &&
                          uploadReport.parsing_errors.length > 0 && (
                            <div className="space-y-1.5 border-t border-slate-800 pt-3">
                              <p className="text-xs font-medium text-slate-300">
                                Parsing Errors ({uploadReport.parsing_errors.length})
                              </p>
                              <ul className="max-h-32 space-y-1 overflow-y-auto text-xs text-slate-400">
                                {uploadReport.parsing_errors
                                  .slice(0, 5)
                                  .map((err, idx) => (
                                    <li
                                      key={`${err.line_number ?? err.record_number}-${idx}`}
                                      className="rounded bg-slate-950/60 px-2.5 py-1.5"
                                    >
                                      <span className="font-semibold text-red-300">
                                        {err.line_number
                                          ? `Line ${err.line_number}`
                                          : `Record ${err.record_number}`}
                                        :
                                      </span>{' '}
                                      {err.reason}
                                    </li>
                                  ))}
                                {uploadReport.parsing_errors.length > 5 && (
                                  <li className="px-1 text-[11px] text-slate-500">
                                    ...and {uploadReport.parsing_errors.length - 5} more error(s).
                                  </li>
                                )}
                              </ul>
                            </div>
                          )}
                      </div>
                    )}

                    {/* Modal Footer */}
                    <div className="flex items-center justify-end gap-3 border-t border-slate-800 pt-4">
                      <button
                        type="button"
                        onClick={closeUploadModal}
                        disabled={uploadingLogs}
                        className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                      >
                        Close
                      </button>

                      <button
                        type="submit"
                        disabled={uploadingLogs || !uploadFile || !uploadApplicationId}
                        className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-500 disabled:opacity-50"
                      >
                        <Upload size={16} />
                        {uploadingLogs ? 'Uploading...' : 'Upload'}
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Anomalies Page */}
        {activePage === 'Anomalies' && (
          <div className="space-y-6 p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-2xl font-bold">Anomaly Detection</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Detect critical events and unusual log volume in your applications.
                </p>
              </div>

              <button
                onClick={() => fetchAnomalies(selectedApplicationId)}
                disabled={loadingAnomalies || loadingApplications || !selectedApplicationId}
                className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm hover:bg-blue-500 disabled:opacity-50"
              >
                <RefreshCw
                  size={16}
                  className={loadingAnomalies ? 'animate-spin' : ''}
                />
                {loadingAnomalies ? 'Detecting...' : 'Run Detection'}
              </button>
            </div>

            {/* Application Selection */}
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
              <label className="mb-2 block text-sm text-slate-400">
                Select Application
              </label>

              <select
                value={selectedApplicationId}
                onChange={(event) =>
                  handleAnomalyApplicationChange(event.target.value)
                }
                disabled={loadingApplications || applications.length === 0}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm outline-none focus:border-blue-500 sm:max-w-md"
              >
                {applications.map((application) => (
                  <option key={application.id} value={application.id}>
                    {application.name}
                  </option>
                ))}
              </select>

              {loadingApplications && (
                <p className="mt-2 text-xs text-blue-400">
                  Loading applications...
                </p>
              )}

              {!loadingApplications && applications.length === 0 && (
                <p className="mt-2 text-xs text-slate-400">
                  No applications are registered yet.
                </p>
              )}

              {applicationError && (
                <p className="mt-2 text-sm text-red-400">
                  {applicationError}
                </p>
              )}
            </div>

            {/* Anomaly Summary */}
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                <div className="flex items-center justify-between">
                  <p className="text-sm text-slate-400">Total Anomalies</p>
                  <AlertTriangle className="text-orange-400" size={21} />
                </div>

                <h4 className="mt-3 text-3xl font-bold">
                  {totalAnomalies}
                </h4>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                <div className="flex items-center justify-between">
                  <p className="text-sm text-slate-400">Critical Anomalies</p>
                  <AlertTriangle className="text-red-400" size={21} />
                </div>

                <h4 className="mt-3 text-3xl font-bold">
                  {criticalAnomalies}
                </h4>
              </div>
            </div>

            {/* Loading State */}
            {loadingAnomalies && (
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-8 text-center">
                <RefreshCw
                  size={28}
                  className="mx-auto animate-spin text-blue-400"
                />

                <p className="mt-3 text-sm text-blue-400">
                  Analyzing application logs...
                </p>

                <p className="mt-1 text-xs text-slate-500">
                  Please wait while the detection process runs.
                </p>
              </div>
            )}

            {/* Error State */}
            {anomalyError && (
              <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-5">
                <p className="text-sm text-red-400">{anomalyError}</p>

                <button
                  onClick={() => fetchAnomalies(selectedApplicationId)}
                  disabled={loadingAnomalies}
                  className="mt-3 text-sm text-blue-400"
                >
                  Try again
                </button>
              </div>
            )}

            {/* Detection Results */}
            {!loadingAnomalies && !anomalyError && anomalyHasRun && (
              <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900">
                <div className="border-b border-slate-800 p-5">
                  <h4 className="font-semibold">Detection Results</h4>

                  <p className="mt-1 text-xs text-slate-500">
                    Latest anomaly detection results from the backend.
                  </p>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full min-w-[750px] text-left text-sm">
                    <thead className="border-b border-slate-800 bg-slate-800/50 text-xs uppercase text-slate-400">
                      <tr>
                        <th className="px-5 py-4">ID</th>
                        <th className="px-5 py-4">Severity</th>
                        <th className="px-5 py-4">Anomaly Score</th>
                        <th className="px-5 py-4">Description</th>
                        <th className="px-5 py-4">Detected At</th>
                      </tr>
                    </thead>

                    <tbody className="divide-y divide-slate-800">
                      {anomalies.map((anomaly) => (
                        <tr key={anomaly.id} className="hover:bg-slate-800/40">
                          <td className="px-5 py-4 text-slate-400">
                            #{anomaly.id}
                          </td>

                          <td className="px-5 py-4">
                            <span
                              className={`rounded-md px-2 py-1 text-xs font-semibold ${anomalySeverityStyle(anomaly.severity)}`}
                            >
                              {anomaly.severity}
                            </span>
                          </td>

                          <td className="px-5 py-4 font-medium text-slate-300">
                            {Number(anomaly.anomaly_score).toFixed(4)}
                          </td>

                          <td className="max-w-md whitespace-normal break-words px-5 py-4 text-slate-300">
                            {anomaly.description}
                          </td>

                          <td className="whitespace-nowrap px-5 py-4 text-xs text-slate-400">
                            {anomaly.detected_at
                              ? new Date(anomaly.detected_at).toLocaleString()
                              : 'Not available'}
                          </td>
                        </tr>
                      ))}

                      {anomalies.length === 0 && (
                        <tr>
                          <td
                            colSpan="5"
                            className="px-5 py-10 text-center text-slate-500"
                          >
                            No anomalies detected for this application.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Initial State */}
            {!loadingAnomalies && !anomalyError && !anomalyHasRun && (
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-10 text-center">
                <AlertTriangle
                  size={35}
                  className="mx-auto text-orange-400"
                />

                <h4 className="mt-4 font-semibold">
                  Ready for Anomaly Detection
                </h4>

                <p className="mt-2 text-sm text-slate-400">
                  Select an application and click Run Detection to analyze its logs.
                </p>
              </div>
            )}
          </div>
        )}

        {/* AI Analysis Page */}
        {activePage === 'AI Analysis' && (
          <div className="space-y-6 p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-2xl font-bold">AI Root Cause Analysis</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Analyze application logs using local Ollama AI.
                </p>
              </div>

              <button
                onClick={() => runAIAnalysis(selectedApplicationId)}
                disabled={
                  loadingAI ||
                  loadingApplications ||
                  applications.length === 0 ||
                  aiEnvironments.length === 0
                }
                className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm hover:bg-blue-500 disabled:opacity-50"
              >
                <BrainCircuit
                  size={17}
                  className={loadingAI ? 'animate-pulse' : ''}
                />

                {loadingAI ? 'Analyzing...' : 'Generate AI Analysis'}
              </button>
            </div>

            {/* Application & Filter Selection */}
            <div className="space-y-5 rounded-xl border border-slate-800 bg-slate-900 p-5">
              <div className="grid gap-4 md:grid-cols-2">
                <div>
                  <label
                    htmlFor="ai-application-select"
                    className="mb-2 block text-sm text-slate-400"
                  >
                    Select Application
                  </label>

                  <select
                    id="ai-application-select"
                    value={selectedApplicationId}
                    onChange={(event) =>
                      handleAIApplicationChange(event.target.value)
                    }
                    disabled={
                      loadingApplications ||
                      applications.length === 0 ||
                      loadingAI
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
                  >
                    {applications.map((application) => (
                      <option key={application.id} value={application.id}>
                        {application.name}
                      </option>
                    ))}
                  </select>

                  {loadingApplications && (
                    <p className="mt-2 text-xs text-blue-400">
                      Loading applications...
                    </p>
                  )}

                  {!loadingApplications && applications.length === 0 && (
                    <p className="mt-2 text-xs text-slate-400">
                      No registered applications found.
                    </p>
                  )}

                  {applicationError && (
                    <p className="mt-2 text-sm text-red-400">
                      {applicationError}
                    </p>
                  )}
                </div>

                <div>
                  <label
                    htmlFor="ai-time-range-select"
                    className="mb-2 block text-sm text-slate-400"
                  >
                    Time Range
                  </label>

                  <select
                    id="ai-time-range-select"
                    value={aiWindowHours}
                    onChange={(event) => {
                      setAiWindowHours(event.target.value)
                      setAiError('')
                    }}
                    disabled={loadingAI}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm outline-none focus:border-blue-500 disabled:opacity-50"
                  >
                    {AI_TIME_RANGE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="border-t border-slate-800 pt-4">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm text-slate-400">
                    Environment Filter
                  </span>
                  <span className="text-xs text-slate-500">
                    {aiEnvironments.length === 0
                      ? 'None selected'
                      : aiEnvironments.length === AI_ENVIRONMENT_OPTIONS.length
                        ? 'Selected: all (production, development, testing, unknown)'
                        : `Selected: ${aiEnvironments.join(', ')}`}
                  </span>
                </div>

                <div className="flex flex-wrap gap-2">
                  {AI_ENVIRONMENT_OPTIONS.map((option) => {
                    const active = aiEnvironments.includes(option.value)
                    return (
                      <button
                        key={option.value}
                        type="button"
                        aria-pressed={active}
                        onClick={() => handleToggleAIEnvironment(option.value)}
                        disabled={loadingAI}
                        className={`rounded-lg border px-3.5 py-2 text-xs font-medium transition disabled:opacity-50 ${
                          active
                            ? 'border-blue-500 bg-blue-600/20 text-blue-300'
                            : 'border-slate-700 bg-slate-950 text-slate-400 hover:bg-slate-800 hover:text-slate-200'
                        }`}
                      >
                        {option.label}
                      </button>
                    )
                  })}

                  <button
                    type="button"
                    aria-pressed={
                      aiEnvironments.length === AI_ENVIRONMENT_OPTIONS.length
                    }
                    onClick={() => handleToggleAIEnvironment('all')}
                    disabled={loadingAI}
                    className={`rounded-lg border px-3.5 py-2 text-xs font-medium transition disabled:opacity-50 ${
                      aiEnvironments.length === AI_ENVIRONMENT_OPTIONS.length
                        ? 'border-purple-500 bg-purple-600/20 text-purple-300'
                        : 'border-slate-700 bg-slate-950 text-slate-400 hover:bg-slate-800 hover:text-slate-200'
                    }`}
                  >
                    All
                  </button>
                </div>

                {aiEnvironments.length === 0 && (
                  <p className="mt-2 text-xs text-orange-400">
                    Select at least one environment to run AI analysis.
                  </p>
                )}
              </div>
            </div>

            {/* Loading State */}
            {loadingAI && (
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-10 text-center">
                <BrainCircuit
                  size={36}
                  className="mx-auto animate-pulse text-purple-400"
                />

                <h4 className="mt-4 font-semibold">
                  AI is analyzing your logs
                </h4>

                <p className="mt-2 text-sm text-slate-400">
                  Ollama Llama 3.2 is generating possible root causes and recommendations.
                </p>

                <p className="mt-2 text-xs text-slate-500">
                  This may take a few minutes. Please wait.
                </p>
              </div>
            )}

            {/* Error State */}
            {aiError && (
              <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-5">
                <p className="text-sm text-red-400">{aiError}</p>

                <button
                  onClick={() => runAIAnalysis(selectedApplicationId)}
                  disabled={loadingAI}
                  className="mt-3 text-sm text-blue-400"
                >
                  Try again
                </button>
              </div>
            )}

            {/* AI Analysis Results */}
            {!loadingAI && !aiError && aiHasRun && aiAnalysis && (
              <div className="space-y-5">

                {/* Analysis Information */}
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                    <p className="text-sm text-slate-400">Analysis ID</p>
                    <h4 className="mt-2 text-2xl font-bold">
                      #{aiAnalysis.id}
                    </h4>
                  </div>

                  <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                    <p className="text-sm text-slate-400">AI Model</p>
                    <h4 className="mt-2 text-xl font-bold text-purple-400">
                      {aiAnalysis.model_name || 'Ollama'}
                    </h4>
                  </div>

                  <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                    <p className="text-sm text-slate-400">Time Range</p>
                    <h4 className="mt-2 text-lg font-semibold text-blue-300">
                      {formatTimeRangeLabel(
                        aiAnalysis.selection_metadata?.window_hours ??
                          lastAiFilters?.windowHours ??
                          aiWindowHours
                      )}
                    </h4>
                  </div>

                  <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                    <p className="text-sm text-slate-400">Environments</p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {(
                        aiAnalysis.selection_metadata?.environments_included ??
                        lastAiFilters?.environments ??
                        aiEnvironments
                      ).map((env) => (
                        <span
                          key={env}
                          className="rounded-md bg-blue-500/15 px-2 py-0.5 text-xs font-medium capitalize text-blue-300"
                        >
                          {env}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Possible Root Causes */}
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-6">
                  <div className="mb-4 flex items-center gap-3">
                    <div className="rounded-lg bg-red-500/10 p-2 text-red-400">
                      <AlertTriangle size={22} />
                    </div>

                    <h4 className="text-lg font-semibold">
                      Possible Root Causes
                    </h4>
                  </div>

                  <div className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-300">
                    {aiAnalysis.possible_cause ||
                      'No root cause information returned.'}
                  </div>
                </div>

                {/* Supporting Evidence */}
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-6">
                  <div className="mb-4 flex items-center gap-3">
                    <div className="rounded-lg bg-blue-500/10 p-2 text-blue-400">
                      <FileText size={22} />
                    </div>

                    <h4 className="text-lg font-semibold">
                      Supporting Log Evidence
                    </h4>
                  </div>

                  <div className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-300">
                    {aiAnalysis.evidence ||
                      'No supporting evidence returned.'}
                  </div>
                </div>

                {/* Recommendations */}
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-6">
                  <div className="mb-4 flex items-center gap-3">
                    <div className="rounded-lg bg-green-500/10 p-2 text-green-400">
                      <CircleCheck size={22} />
                    </div>

                    <h4 className="text-lg font-semibold">
                      Recommended Troubleshooting and Prevention
                    </h4>
                  </div>

                  <div className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-300">
                    {aiAnalysis.recommendation ||
                      'No recommendations returned.'}
                  </div>
                </div>

                {/* Analysis Timestamp */}
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                  <p className="text-xs text-slate-500">
                    Analysis Generated
                  </p>

                  <p className="mt-2 text-sm text-slate-300">
                    {aiAnalysis.created_at
                      ? new Date(aiAnalysis.created_at).toLocaleString()
                      : 'Not available'}
                  </p>
                </div>

                <p className="text-xs text-slate-500">
                  AI findings are possible explanations based on available logs,
                  not confirmed diagnoses. Verify them before taking action.
                </p>
              </div>
            )}

            {/* Initial State */}
            {!loadingAI && !aiError && !aiHasRun && (
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-10 text-center">
                <BrainCircuit
                  size={40}
                  className="mx-auto text-purple-400"
                />

                <h4 className="mt-4 font-semibold">
                  Ready for AI Analysis
                </h4>

                <p className="mt-2 text-sm text-slate-400">
                  Select an application and click Generate AI Analysis.
                </p>
              </div>
            )}
          </div>
        )}

        {/* Overview Page */}
        {activePage === 'Overview' && (
          <div className="space-y-6 p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-2xl font-bold">System Overview</h3>
                <p className="mt-1 text-sm text-slate-400">
                  Monitor application logs and detect issues.
                </p>
              </div>

              <div className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300">
                <Clock size={15} className="mr-2 inline" />
                Demo Dashboard
              </div>
            </div>

            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {stats.map((stat) => {
                const Icon = stat.icon

                const iconColors = {
                  blue: 'bg-blue-500/10 text-blue-400',
                  purple: 'bg-purple-500/10 text-purple-400',
                  red: 'bg-red-500/10 text-red-400',
                  orange: 'bg-orange-500/10 text-orange-400',
                }

                return (
                  <div
                    key={stat.title}
                    className="rounded-xl border border-slate-800 bg-slate-900 p-5"
                  >
                    <div className="flex items-center justify-between">
                      <p className="text-sm text-slate-400">
                        {stat.title}
                      </p>

                      <div className={`rounded-lg p-2 ${iconColors[stat.color]}`}>
                        <Icon size={20} />
                      </div>
                    </div>

                    <h4 className="mt-4 text-3xl font-bold">
                      {stat.value}
                    </h4>

                    <p className="mt-2 text-xs text-slate-500">
                      {stat.change}
                    </p>
                  </div>
                )
              })}
            </section>

            <section className="grid gap-6 xl:grid-cols-3">
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-5 xl:col-span-2">
                <div className="mb-6">
                  <h3 className="font-semibold">Log Activity</h3>
                  <p className="mt-1 text-xs text-slate-500">
                    Sample log volume throughout the day
                  </p>
                </div>

                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartData}>
                      <defs>
                        <linearGradient
                          id="logGradient"
                          x1="0"
                          y1="0"
                          x2="0"
                          y2="1"
                        >
                          <stop offset="0%" stopColor="#3b82f6" stopOpacity={0.35} />
                          <stop offset="100%" stopColor="#3b82f6" stopOpacity={0} />
                        </linearGradient>
                      </defs>

                      <CartesianGrid stroke="#334155" strokeDasharray="3 3" />
                      <XAxis dataKey="time" stroke="#94a3b8" fontSize={12} />
                      <YAxis stroke="#94a3b8" fontSize={12} />

                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '8px',
                          color: '#fff',
                        }}
                      />

                      <Area
                        type="monotone"
                        dataKey="logs"
                        stroke="#3b82f6"
                        strokeWidth={2}
                        fill="url(#logGradient)"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                <h3 className="font-semibold">System Health</h3>
                <p className="mt-1 text-xs text-slate-500">
                  Sample monitoring status
                </p>

                <div className="mt-6 space-y-5">
                  {[
                    {
                      label: 'API Service',
                      status: backendHealth,
                      icon: CircleCheck,
                      color:
                        backendHealth === 'Healthy'
                          ? 'text-green-400'
                          : backendHealth === 'Unavailable'
                            ? 'text-red-400'
                            : 'text-yellow-400',
                    },
                    {
                      label: 'Database',
                      status: backendHealth === 'Healthy' ? 'Active' : 'Unknown',
                      icon: CircleCheck,
                      color:
                        backendHealth === 'Healthy'
                          ? 'text-green-400'
                          : 'text-slate-400',
                    },
                    {
                      label: 'Log Processing',
                      status: 'Ready',
                      icon: TrendingUp,
                      color: 'text-blue-400',
                    },
                    {
                      label: 'AI Analysis',
                      status: 'Ollama Local',
                      icon: BrainCircuit,
                      color: 'text-purple-400',
                    },
                  ].map((item) => {
                    const Icon = item.icon

                    return (
                      <div
                        key={item.label}
                        className="flex items-center justify-between"
                      >
                        <div className="flex items-center gap-3">
                          <Icon className={item.color} size={20} />
                          <span className="text-sm">{item.label}</span>
                        </div>

                        <span className={`text-xs ${item.color}`}>
                          {item.status}
                        </span>
                      </div>
                    )
                  })}
                </div>

                <div
                  className={`mt-8 rounded-lg p-4 ${
                    backendHealth === 'Healthy'
                      ? 'bg-green-500/10'
                      : 'bg-orange-500/10'
                  }`}
                >
                  <p
                    className={`text-sm font-medium ${
                      backendHealth === 'Healthy'
                        ? 'text-green-400'
                        : 'text-orange-400'
                    }`}
                  >
                    {backendHealth === 'Healthy'
                      ? 'Backend API reachable'
                      : 'Backend API status: ' + backendHealth}
                  </p>

                  <p className="mt-1 text-xs text-slate-400">
                    Open Log Explorer, Anomalies, or AI Analysis to inspect live application data.
                  </p>
                </div>
              </div>
            </section>

            <section className="rounded-xl border border-slate-800 bg-slate-900 p-5">
              <div className="mb-5">
                <h3 className="font-semibold">Recent Activity</h3>
                <p className="mt-1 text-xs text-slate-500">
                  Example application events
                </p>
              </div>

              <div className="space-y-4">
                {[
                  {
                    level: 'ERROR',
                    message: 'Database connection failed',
                    app: 'Payment Service',
                    time: '2 minutes ago',
                    color: 'text-red-400 bg-red-500/10',
                  },
                  {
                    level: 'WARNING',
                    message: 'High response time detected',
                    app: 'User Service',
                    time: '8 minutes ago',
                    color: 'text-orange-400 bg-orange-500/10',
                  },
                  {
                    level: 'INFO',
                    message: 'Application started successfully',
                    app: 'Notification Service',
                    time: '15 minutes ago',
                    color: 'text-blue-400 bg-blue-500/10',
                  },
                ].map((log, index) => (
                  <div
                    key={index}
                    className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4 last:border-0 last:pb-0"
                  >
                    <div className="flex items-center gap-3">
                      <span className={`rounded-md px-2 py-1 text-xs font-semibold ${log.color}`}>
                        {log.level}
                      </span>

                      <div>
                        <p className="text-sm font-medium">
                          {log.message}
                        </p>

                        <p className="mt-1 text-xs text-slate-500">
                          {log.app}
                        </p>
                      </div>
                    </div>

                    <span className="text-xs text-slate-500">
                      {log.time}
                    </span>
                  </div>
                ))}
              </div>
            </section>

            <footer className="py-3 text-center text-xs text-slate-600">
              TraceMind AI © 2026 · Intelligent Application Log Analysis
            </footer>
          </div>
        )}

        {/* Settings Page */}
        {activePage === 'Settings' && (
          <div className="space-y-6 p-6">
            <div>
              <h3 className="text-2xl font-bold">Settings</h3>
              <p className="mt-1 text-sm text-slate-400">
                Account details, backend connectivity, and integration reference.
              </p>
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-6">
                <h4 className="text-lg font-semibold">Account Profile</h4>
                <div className="mt-4 space-y-3 text-sm">
                  <div className="flex justify-between border-b border-slate-800 pb-3">
                    <span className="text-slate-400">Username</span>
                    <span className="font-medium text-slate-100">{displayName}</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800 pb-3">
                    <span className="text-slate-400">Email</span>
                    <span className="font-medium text-slate-100">{displayEmail}</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800 pb-3">
                    <span className="text-slate-400">User ID</span>
                    <span className="font-medium text-slate-100">
                      {user?.id ?? 'N/A'}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">Owned Applications</span>
                    <span className="font-medium text-slate-100">
                      {applications.length}
                    </span>
                  </div>
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900 p-6">
                <h4 className="text-lg font-semibold">Platform Connection</h4>
                <div className="mt-4 space-y-3 text-sm">
                  <div className="flex justify-between border-b border-slate-800 pb-3">
                    <span className="text-slate-400">Backend API</span>
                    <span className="font-mono text-xs text-blue-300">
                      {api.defaults.baseURL}
                    </span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800 pb-3">
                    <span className="text-slate-400">API Health</span>
                    <span
                      className={
                        backendHealth === 'Healthy'
                          ? 'font-medium text-green-400'
                          : backendHealth === 'Unavailable'
                            ? 'font-medium text-red-400'
                            : 'font-medium text-yellow-400'
                      }
                    >
                      {backendHealth}
                    </span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800 pb-3">
                    <span className="text-slate-400">External Ingestion</span>
                    <span className="font-mono text-xs text-slate-300">
                      POST /api/integrations/logs/
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">Auth Header</span>
                    <span className="font-mono text-xs text-slate-300">
                      x-api-key
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900 p-6">
              <h4 className="text-lg font-semibold">External Log Integration Example</h4>
              <p className="mt-1 text-sm text-slate-400">
                Create or regenerate an application API key on the Applications page, then send logs with the <code className="rounded bg-slate-800 px-1.5 py-0.5 text-xs text-blue-300">x-api-key</code> header.
              </p>
              <pre className="mt-4 overflow-x-auto rounded-lg border border-slate-800 bg-slate-950 p-4 text-xs text-slate-300">
{`curl -X POST "${api.defaults.baseURL}/api/integrations/logs/" \\
  -H "Content-Type: application/json" \\
  -H "x-api-key: YOUR_APPLICATION_API_KEY" \\
  -d '{"level": "ERROR", "source": "payment.py", "message": "Timeout", "environment": "production"}'`}
              </pre>
            </div>

            <div className="flex justify-end">
              <button
                type="button"
                onClick={onLogout}
                className="flex items-center gap-2 rounded-lg border border-red-800 bg-red-950/30 px-4 py-2.5 text-sm text-red-400 hover:bg-red-950"
              >
                <LogOut size={16} />
                Sign Out
              </button>
            </div>
          </div>
        )}

      </main>
    </div>
  )
}

export default App
