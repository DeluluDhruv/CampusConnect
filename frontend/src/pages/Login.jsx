import { useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import Button from '../components/Button.jsx'
import Icon from '../components/Icon.jsx'
import { PasswordField, TextField } from '../components/Fields.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

export default function Login() {
  useDocumentTitle('Log in')
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const goTo = location.state?.from || '/dashboard' // where the user was heading before being sent here

  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const alertRef = useRef(null)

  const showFormError = (message) => {
    setFormError(message)
    setTimeout(() => alertRef.current?.focus(), 0)
  }

  const onSubmit = async (e) => {
    e.preventDefault()
    setFormError('')
    const next = {}
    if (!identifier.trim()) next.identifier = 'Enter your email address.'
    if (!password) next.password = 'Enter your password.'
    setErrors(next)
    if (Object.keys(next).length) return

    setSubmitting(true)
    try {
      await login({ email: identifier.trim(), password })
      navigate(goTo, { replace: true })
    } catch (err) {
      setPassword('') // never keep a rejected password around
      if (err.code === 'validation_error') {
        setErrors({ identifier: err.fieldMessage('email'), password: err.fieldMessage('password') })
      } else {
        showFormError(err.message) // wrong credentials, database offline, server unreachable...
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="container auth">
      <div className="card auth__card">
        <span className="eyebrow">Welcome back</span>
        <h1>Log in</h1>
        {location.state?.from && !formError && (
          <div className="alert alert--info" role="status">
            <Icon name="alert" size={20} />
            <div><p>Please log in to continue.</p></div>
          </div>
        )}
        {formError && (
          <div className="alert alert--error" role="alert" ref={alertRef} tabIndex={-1}>
            <Icon name="alert" size={20} />
            <div><h2>Couldn’t log you in</h2><p>{formError}</p></div>
          </div>
        )}
        <form onSubmit={onSubmit} noValidate>
          <TextField label="Email" type="email" required autoComplete="username" value={identifier}
            onChange={(e) => { setIdentifier(e.target.value); setErrors((er) => ({ ...er, identifier: '' })) }} error={errors.identifier} />
          <PasswordField label="Password" required autoComplete="current-password" value={password}
            onChange={(e) => { setPassword(e.target.value); setErrors((er) => ({ ...er, password: '' })) }} error={errors.password} />
          <Button type="submit" variant="primary" block disabled={submitting}>{submitting ? 'Logging in…' : 'Log in'}</Button>
        </form>
        <p className="auth__switch">New here? <Link to="/register">Create an account</Link></p>
      </div>
    </div>
  )
}
