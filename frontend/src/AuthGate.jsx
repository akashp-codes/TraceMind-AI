import { useEffect, useState } from 'react'
import Login from './components/Login'
import App from './App'
import { getCurrentUser, isAuthenticated, logout } from './api/authApi'

function AuthGate() {
  const [authenticated, setAuthenticated] = useState(false)
  const [currentUser, setCurrentUser] = useState(null)
  const [checking, setChecking] = useState(true)

  useEffect(() => {
    const verifySession = async () => {
      if (!isAuthenticated()) {
        setChecking(false)
        return
      }

      try {
        const user = await getCurrentUser()
        setCurrentUser(user)
        setAuthenticated(true)
      } catch {
        logout()
        setCurrentUser(null)
        setAuthenticated(false)
      } finally {
        setChecking(false)
      }
    }

    verifySession()
  }, [])

  useEffect(() => {
    const handleUnauthorized = () => {
      logout()
      setCurrentUser(null)
      setAuthenticated(false)
    }

    window.addEventListener('tracemind:unauthorized', handleUnauthorized)
    return () => {
      window.removeEventListener('tracemind:unauthorized', handleUnauthorized)
    }
  }, [])

  const handleLoginSuccess = async () => {
    try {
      const user = await getCurrentUser()
      setCurrentUser(user)
      setAuthenticated(true)
    } catch {
      logout()
      setCurrentUser(null)
      setAuthenticated(false)
    }
  }

  const handleLogout = () => {
    logout()
    setCurrentUser(null)
    setAuthenticated(false)
  }

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
        Checking authentication...
      </div>
    )
  }

  if (!authenticated) {
    return <Login onLoginSuccess={handleLoginSuccess} />
  }

  return <App onLogout={handleLogout} user={currentUser} />
}

export default AuthGate