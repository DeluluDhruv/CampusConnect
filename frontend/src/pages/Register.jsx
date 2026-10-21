import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import Button from '../components/Button.jsx'
import Icon from '../components/Icon.jsx'
import { PasswordField, TextField } from '../components/Fields.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

// Quick checks in the browser for fast feedback. The server checks everything again (never trust the browser).
function validate({ name, email, password, confirm }) {
  const e = {}
  if (!name.trim()) e.name = 'Enter your name.'
  else if (name.trim().length > 100) e.name = 'Use 100 characters or fewer.'
  if (!email.trim()) e.email = 'Enter your email address.'
  else if (!EMAIL_RE.test(email.trim())) e.email = 'Enter a valid email address, like name@college.edu.'
  if (!password) e.password = 'Choose a password.'
  else if (password.length < 8) e.password = 'Use at least 8 characters.'
  else if (password.length > 128) e.password = 'Use 128 characters or fewer.'
  if (!confirm) e.confirm = 'Type the password again.'
  else if (confirm !== password) e.confirm = 'The passwords do not match.'
  return e
}

export default function Register() {
  useDocumentTitle('Create account')
  const { register } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ name: '', email: '', password: '', confirm: '' })
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const alertRef = useRef(null)

  const update = (key) => (e) => {
    setForm((f) => ({ ...f, [key]: e.target.value }))
    setErrors((er) => ({ ...er, [key]: '' }))
  }

  const onSubmit = async (e) => {
    e.preventDefault()
    setFormError('')
    const found = validate(form)
    setErrors(found)
    if (Object.keys(found).length) return

    setSubmitting(true)
    try {
      await register({ displayName: form.name.trim(), email: form.email.trim(), password: form.password })
      navigate('/dashboard', { replace: true })
    } catch (err) {
      setForm((f) => ({ ...f, password: '', confirm: '' }))
      if (err.code === 'email_taken') {
        setErrors({ email: 'An account with this email already exists. Try logging in instead.' })
      } else if (err.code === 'validation_error') {
        setErrors({ name: err.fieldMessage('display_name'), email: err.fieldMessage('email'), password: err.fieldMessage('password') })
      } else {
        setFormError(err.message) // database offline, server unreachable...
        setTimeout(() => alertRef.current?.focus(), 0)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="container auth">
      <div className="card auth__card">
        <span className="eyebrow">Join CampusConnect</span>
        <h1>Create an account</h1>
        {formError && (
          <div className="alert alert--error" role="alert" ref={alertRef} tabIndex={-1}>
            <Icon name="alert" size={20} />
            <div><h2>Couldn’t create your account</h2><p>{formError}</p></div>
          </div>
        )}
        <form onSubmit={onSubmit} noValidate>
          <TextField label="Full name" required autoComplete="name" value={form.name} onChange={update('name')} error={errors.name} />
          <TextField label="Email" type="email" required autoComplete="email" value={form.email} onChange={update('email')} error={errors.email}
            hint="We only ask for what an account needs: name, email and password." />
          <PasswordField label="Password" required autoComplete="new-password" value={form.password} onChange={update('password')}
            error={errors.password} hint="At least 8 characters." />
          <PasswordField label="Confirm password" required autoComplete="new-password" value={form.confirm} onChange={update('confirm')} error={errors.confirm} />
          <Button type="submit" variant="primary" block disabled={submitting}>{submitting ? 'Creating account…' : 'Create account'}</Button>
        </form>
        <p className="auth__switch">Already have an account? <Link to="/login">Log in</Link></p>
      </div>
    </div>
  )
}
