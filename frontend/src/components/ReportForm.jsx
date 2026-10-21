import { useEffect, useRef, useState } from 'react'
import Button from './Button.jsx'
import Icon from './Icon.jsx'
import { SelectField, TextArea, TextField } from './Fields.jsx'
import { CATEGORIES, LOCATIONS } from '../data/options.js'
import { photoUrl } from '../services/reportsService.js'

const MAX_PHOTO_MB = 5
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const today = () => new Date().toISOString().slice(0, 10)
const LONG_NUMBER = /\d{9,}/
const EMAIL_LIKE = /[^\s@]+@[^\s@]+\.[^\s@]+/

const EMPTY = { title: '', category: '', description: '', location: '', event_date: '', distinguishing_details: '', private_verification_detail: '', verification_question: '' }
const FIELD_ID = {
  title: 'report-title', category: 'report-category', description: 'report-description', location: 'report-location',
  event_date: 'report-date', distinguishing_details: 'report-details', private_verification_detail: 'report-private', verification_question: 'report-question', photo: 'report-photo',
}

const looksSensitive = (text) => LONG_NUMBER.test(text.replace(/[\s\-.]/g, '')) || EMAIL_LIKE.test(text)

// Quick checks for fast feedback. The server enforces every rule again: the browser is never trusted.
function validate(f, type, photo) {
  const e = {}
  const title = f.title.trim()
  if (!title) e.title = 'Enter a short title, for example “Blue calculator”.'
  else if (title.length < 3) e.title = 'The title must be at least 3 characters.'
  else if (title.length > 100) e.title = 'The title must be 100 characters or fewer.'
  else if (looksSensitive(title)) e.title = 'Please leave phone numbers, ID numbers and email addresses out of the title.'
  if (!f.category) e.category = 'Choose a category.'
  const desc = f.description.trim()
  if (!desc) e.description = 'Describe the item so others can recognise it.'
  else if (desc.length < 10) e.description = 'Add a little more detail (at least 10 characters).'
  else if (desc.length > 1000) e.description = 'Keep the description under 1000 characters.'
  else if (looksSensitive(desc)) e.description = 'Please leave phone numbers, ID numbers and email addresses out of the description.'
  if (!f.location) e.location = 'Choose the approximate location.'
  if (!f.event_date) e.event_date = `Enter the date the item was ${type === 'lost' ? 'lost' : 'found'}.`
  else if (f.event_date > today()) e.event_date = 'The date cannot be in the future.'
  if (f.distinguishing_details.trim() && looksSensitive(f.distinguishing_details)) {
    e.distinguishing_details = 'Please leave phone numbers, ID numbers and email addresses out of this field.'
  }
  if (type === 'found' && f.private_verification_detail.trim().length < 3) {
    e.private_verification_detail = 'Add one detail only the owner would know (kept private).'
  }
  const q = f.verification_question.trim()
  if (type === 'found' && q) {
    if (q.length < 5) e.verification_question = 'The question must be at least 5 characters.'
    else if (looksSensitive(q)) e.verification_question = 'Please leave phone numbers, ID numbers and email addresses out of the question.'
    else if (f.private_verification_detail.trim() && q.toLowerCase().includes(f.private_verification_detail.trim().toLowerCase())) e.verification_question = 'The question must not contain the private answer.'
  }
  if (photo) {
    if (!PHOTO_TYPES.includes(photo.type)) e.photo = 'Choose a JPG, PNG or WebP image.'
    else if (photo.size > MAX_PHOTO_MB * 1024 * 1024) e.photo = `The photo must be under ${MAX_PHOTO_MB} MB.`
  }
  return e
}

/**
 * One form for creating AND editing a report.
 *  - type:      'lost' | 'found' (in edit mode it is fixed)
 *  - onTypeChange: provided only when the type may be switched (create mode)
 *  - initial:   starting values in edit mode
 *  - existingPhotoId: id of a report that already has a photo (edit mode)
 *  - onSubmit({ type, fields, photo, removePhoto }): async; throw an ApiError to show server messages
 */
export default function ReportForm({ type, onTypeChange, initial, existingPhotoId, submitLabel, onSubmit }) {
  const [form, setForm] = useState({ ...EMPTY, ...initial })
  const [photo, setPhoto] = useState(null)
  const [photoPreview, setPhotoPreview] = useState('')
  const [removePhoto, setRemovePhoto] = useState(false)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const summaryRef = useRef(null)

  useEffect(() => {
    if (!photo) { setPhotoPreview(''); return undefined }
    const url = URL.createObjectURL(photo)
    setPhotoPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [photo])

  const errorKeys = Object.keys(errors).filter((k) => errors[k])
  useEffect(() => { if (errorKeys.length || formError) summaryRef.current?.focus() }, [errors, formError]) // eslint-disable-line react-hooks/exhaustive-deps

  const update = (key) => (e) => {
    setForm((f) => ({ ...f, [key]: e.target.value }))
    setErrors((er) => ({ ...er, [key]: '' }))
  }

  const submit = async (e) => {
    e.preventDefault()
    setFormError('')
    const found = validate(form, type, photo)
    setErrors(found)
    if (Object.keys(found).length) return

    setSubmitting(true)
    try {
      await onSubmit({
        type,
        fields: {
          title: form.title.trim(), category: form.category, description: form.description.trim(), location: form.location,
          event_date: form.event_date, distinguishing_details: form.distinguishing_details.trim() || null,
          ...(type === 'found' && { private_verification_detail: form.private_verification_detail.trim(), verification_question: form.verification_question.trim() || null }),
        },
        photo,
        removePhoto,
      })
    } catch (err) {
      if (err.code === 'validation_error' && err.fields?.length) {
        const next = {}
        err.fields.forEach((f) => { next[f.field] = f.message })
        setErrors(next)
      } else {
        setFormError(err.message)
      }
    } finally {
      setSubmitting(false)
    }
  }

  const focusField = (key) => (e) => { e.preventDefault(); document.getElementById(FIELD_ID[key])?.focus() }
  const messages = errorKeys.map((k) => ({ key: k, text: errors[k] }))

  return (
    <form className="card form-card" onSubmit={submit} noValidate aria-label={`${type} item report`}>
      {onTypeChange && (
        <fieldset style={{ border: 0, padding: 0, margin: '0 0 var(--space-5)' }}>
          <legend className="field__label" style={{ marginBottom: 'var(--space-2)' }}>What are you reporting?</legend>
          <div className="segmented">
            {['lost', 'found'].map((t) => (
              <label key={t} className="segmented__item">
                <input type="radio" name="type" value={t} checked={type === t} onChange={() => { onTypeChange(t); setErrors({}) }} />
                <span>{t === 'lost' ? 'I lost an item' : 'I found an item'}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {(messages.length > 0 || formError) && (
        <div className="alert alert--error" role="alert" ref={summaryRef} tabIndex={-1}>
          <Icon name="alert" size={22} />
          <div>
            <h2>{formError ? 'Couldn’t save your report' : `Please fix ${messages.length === 1 ? '1 problem' : `${messages.length} problems`}`}</h2>
            {formError && <p>{formError}</p>}
            {messages.length > 0 && (
              <ul>
                {messages.map((m) => (
                  <li key={m.key}>{FIELD_ID[m.key] ? <a href={`#${FIELD_ID[m.key]}`} onClick={focusField(m.key)}>{m.text}</a> : m.text}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      <div className="form-grid">
        <TextField id={FIELD_ID.title} wide label="Title" required maxLength={100} value={form.title} onChange={update('title')}
          placeholder={type === 'lost' ? 'e.g. Blue scientific calculator' : 'e.g. Scientific calculator'} error={errors.title} />
        <SelectField id={FIELD_ID.category} label="Category" required placeholder="Choose a category" options={CATEGORIES}
          value={form.category} onChange={update('category')} error={errors.category} />
        <SelectField id={FIELD_ID.location} label={type === 'lost' ? 'Where did you lose it?' : 'Where did you find it?'} required
          hint="An approximate place is enough." placeholder="Choose a location" options={LOCATIONS}
          value={form.location} onChange={update('location')} error={errors.location} />
        <TextField id={FIELD_ID.event_date} type="date" label={type === 'lost' ? 'Date lost' : 'Date found'} required max={today()}
          value={form.event_date} onChange={update('event_date')} error={errors.event_date} />
        <TextArea id={FIELD_ID.description} wide label="Description" required rows={4} maxLength={1000}
          hint="Colour, brand, size, condition. Don’t include phone numbers, ID numbers or email addresses."
          value={form.description} onChange={update('description')} error={errors.description} />
        <TextArea id={FIELD_ID.distinguishing_details} wide label="Distinguishing details" optional rows={3} maxLength={500}
          hint="Stickers, scratches, engraving. This is shown publicly." value={form.distinguishing_details}
          onChange={update('distinguishing_details')} error={errors.distinguishing_details} />
      </div>

      {type === 'found' && (
        <div className="private-box">
          <TextField id={FIELD_ID.private_verification_detail} label="Private verification detail" required maxLength={200}
            hint="Only the owner should know this (e.g. a sticker colour). Only you can see it; it is never shown publicly."
            value={form.private_verification_detail} onChange={update('private_verification_detail')} error={errors.private_verification_detail} />
          <TextField id={FIELD_ID.verification_question} label="Question for claimants" optional maxLength={200}
            hint="Shown publicly to people who want to claim this item, e.g. “What sticker is on the back?”. Never include the answer."
            value={form.verification_question} onChange={update('verification_question')} error={errors.verification_question} />
        </div>
      )}

      <div className="field">
        <label className="field__label" htmlFor={FIELD_ID.photo}>Photo <span className="field__optional">(optional)</span></label>
        <p className="field__hint" id="photo-hint">
          JPG, PNG or WebP, up to {MAX_PHOTO_MB} MB. Avoid showing names, ID numbers or faces. Hidden data such as GPS location is removed when the photo is saved.
        </p>
        {existingPhotoId && !removePhoto && !photo && (
          <div>
            <img className="photo-preview" src={photoUrl(existingPhotoId)} alt="Current photo of this report" />
            <div style={{ marginTop: 'var(--space-2)' }}><Button size="small" onClick={() => setRemovePhoto(true)}>Remove this photo</Button></div>
          </div>
        )}
        {removePhoto && <p className="field__hint">The current photo will be removed when you save. <button type="button" className="link-button" onClick={() => setRemovePhoto(false)}>Undo</button></p>}
        <input id={FIELD_ID.photo} className="input" type="file" accept={PHOTO_TYPES.join(',')}
          onChange={(e) => { setPhoto(e.target.files?.[0] || null); setErrors((er) => ({ ...er, photo: '' })) }}
          aria-invalid={!!errors.photo} aria-describedby={`photo-hint${errors.photo ? ' photo-error' : ''}`} />
        {errors.photo && <p className="field__error" id="photo-error" role="alert"><Icon name="alert" size={14} /> {errors.photo}</p>}
        {photoPreview && !errors.photo && <img className="photo-preview" src={photoPreview} alt="Preview of the selected photo" />}
      </div>

      <div style={{ display: 'flex', gap: 'var(--space-3)', flexWrap: 'wrap' }}>
        <Button type="submit" variant="primary" disabled={submitting}>{submitting ? 'Saving…' : submitLabel}</Button>
      </div>
    </form>
  )
}
