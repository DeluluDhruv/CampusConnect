import { useEffect, useState } from 'react'
import Button from './Button.jsx'
import Icon from './Icon.jsx'
import { TextField } from './Fields.jsx'
import { LoadingState } from './States.jsx'
import { getMyContact, saveMyContact } from '../services/accountService.js'

/** Where the other person should reach me after a claim is approved. Private: shown to the other party of an APPROVED claim only. */
export default function ContactForm() {
  const [state, setState] = useState({ status: 'loading', error: '' })
  const [value, setValue] = useState('')
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState({ kind: '', text: '' })

  useEffect(() => {
    const controller = new AbortController()
    getMyContact({ signal: controller.signal })
      .then((c) => { setValue(c || ''); setState({ status: 'ready', error: '' }) })
      .catch((err) => err.name !== 'AbortError' && setState({ status: 'error', error: err.message }))
    return () => controller.abort()
  }, [])

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setMessage({ kind: '', text: '' })
    try {
      const saved = await saveMyContact(value.trim() || null)
      setValue(saved || '')
      setMessage({ kind: 'success', text: saved ? 'Saved.' : 'Removed.' })
    } catch (err) {
      setMessage({ kind: 'error', text: err.code === 'validation_error' ? (err.fieldMessage('contact_info') || err.message) : err.message })
    } finally {
      setSaving(false)
    }
  }

  if (state.status === 'loading') return <LoadingState label="Loading…" />
  if (state.status === 'error') return <div className="alert alert--error" role="alert"><Icon name="alert" size={18} /><div><p>{state.error}</p></div></div>
  return (
    <form onSubmit={save} noValidate>
      <TextField label="How should people reach you?" optional maxLength={200} value={value}
        onChange={(e) => { setValue(e.target.value); setMessage({ kind: '', text: '' }) }}
        hint="For example “WhatsApp: …” or “find me at the hostel desk”. Shared only with the other person once a claim involving you is approved." />
      {message.text && <p className={message.kind === 'error' ? 'field__error' : 'field__hint'} role={message.kind === 'error' ? 'alert' : 'status'}>{message.text}</p>}
      <Button type="submit" variant="primary" disabled={saving}>{saving ? 'Saving…' : 'Save contact'}</Button>
    </form>
  )
}
