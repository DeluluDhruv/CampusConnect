// The one place that talks to the backend. Every API call in the app goes through `api()`.
//
// - Sends the login cookie automatically (it is HTTP-only: JavaScript never sees or stores it).
// - Adds the X-Requested-With header the backend requires on changing requests (CSRF protection).
// - Turns every failure into an ApiError with a message that is safe and friendly to show.

export class ApiError extends Error {
  constructor(status, code, message, fields = []) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields // [{ field, message }] for validation errors
  }

  /** Message for one form field, if the server complained about it. */
  fieldMessage(name) {
    return this.fields.find((f) => f.field === name)?.message || ''
  }
}

const UNREACHABLE = 'We can’t reach the CampusConnect server right now. Please try again in a moment.'

export async function api(path, { method = 'GET', body, signal } = {}) {
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      credentials: 'same-origin',
      signal,
      headers: {
        Accept: 'application/json',
        'X-Requested-With': 'CampusConnect',
        // For file uploads the browser must set Content-Type itself (it adds the multipart boundary).
        ...(body !== undefined && !(body instanceof FormData) && { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    })
  } catch (err) {
    if (err.name === 'AbortError') throw err
    throw new ApiError(0, 'network_error', UNREACHABLE)
  }

  let payload = null
  try {
    payload = await response.json()
  } catch {
    /* not JSON (for example the dev proxy could not reach the backend) */
  }

  if (response.ok && payload?.ok) return payload.data
  if (!payload && response.status >= 500) throw new ApiError(0, 'network_error', UNREACHABLE)
  const error = payload?.error
  throw new ApiError(
    response.status,
    error?.code || 'unknown_error',
    error?.message || 'Something went wrong. Please try again.',
    error?.fields || [],
  )
}
