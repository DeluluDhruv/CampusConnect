import { useId, useState } from 'react'
import Icon from './Icon.jsx'

// FieldShell draws the label, hint and error around any input. The ids connect
// them (aria-describedby) so screen readers read the hint and error with the input.
function FieldShell({ ids, label, required, optional, hint, error, wide, children }) {
  return (
    <div className={`field${wide ? ' field--wide' : ''}`}>
      <label className="field__label" htmlFor={ids.input}>
        {label}
        {required && <span className="field__required" aria-hidden="true"> *</span>}
        {required && <span className="visually-hidden"> (required)</span>}
        {optional && <span className="field__optional">(optional)</span>}
      </label>
      {hint && <p className="field__hint" id={ids.hint}>{hint}</p>}
      {children}
      {error && (
        <p className="field__error" id={ids.error} role="alert">
          <Icon name="alert" size={14} /> {error}
        </p>
      )}
    </div>
  )
}

function useIds(id, hint, error) {
  const auto = useId()
  const input = id || auto
  const hintId = `${input}-hint`
  const errorId = `${input}-error`
  const describedBy = [hint && hintId, error && errorId].filter(Boolean).join(' ') || undefined
  return { input, hint: hintId, error: errorId, describedBy }
}

export function TextField({ id, label, required, optional, hint, error, wide, ...inputProps }) {
  const ids = useIds(id, hint, error)
  return (
    <FieldShell {...{ ids, label, required, optional, hint, error, wide }}>
      <input id={ids.input} className="input" aria-invalid={!!error} aria-describedby={ids.describedBy} aria-required={required} {...inputProps} />
    </FieldShell>
  )
}

export function TextArea({ id, label, required, optional, hint, error, wide, ...props }) {
  const ids = useIds(id, hint, error)
  return (
    <FieldShell {...{ ids, label, required, optional, hint, error, wide }}>
      <textarea id={ids.input} className="textarea" aria-invalid={!!error} aria-describedby={ids.describedBy} aria-required={required} {...props} />
    </FieldShell>
  )
}

export function SelectField({ id, label, required, optional, hint, error, wide, options, placeholder, ...props }) {
  const ids = useIds(id, hint, error)
  return (
    <FieldShell {...{ ids, label, required, optional, hint, error, wide }}>
      <select id={ids.input} className="select" aria-invalid={!!error} aria-describedby={ids.describedBy} aria-required={required} {...props}>
        {placeholder && <option value="">{placeholder}</option>}
        {options.map((o) => {
          const opt = typeof o === 'string' ? { value: o, label: o } : o
          return <option key={opt.value} value={opt.value}>{opt.label}</option>
        })}
      </select>
    </FieldShell>
  )
}

// Password input with an accessible show/hide button.
export function PasswordField({ id, label, required, hint, error, wide, ...props }) {
  const ids = useIds(id, hint, error)
  const [visible, setVisible] = useState(false)
  return (
    <FieldShell {...{ ids, label, required, hint, error, wide }}>
      <div className="input-group">
        <input
          id={ids.input} className="input" type={visible ? 'text' : 'password'}
          aria-invalid={!!error} aria-describedby={ids.describedBy} aria-required={required} {...props}
        />
        <button type="button" className="input-group__btn" aria-pressed={visible} onClick={() => setVisible((v) => !v)}>
          {visible ? 'Hide' : 'Show'}
          <span className="visually-hidden"> password</span>
        </button>
      </div>
    </FieldShell>
  )
}
