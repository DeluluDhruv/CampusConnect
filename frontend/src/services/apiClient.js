
export class ApiError extends Error {
  constructor(status, code, message, fields = []) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields
  }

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
