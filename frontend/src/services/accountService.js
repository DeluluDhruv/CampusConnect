// Calls to the account endpoints (the hand-over contact). Pages use these functions and never build URLs themselves.
import { api } from './apiClient.js'

export const getMyContact = ({ signal } = {}) => api('/account/contact', { signal }).then((d) => d.contact_info)

/** Pass null/blank to clear it. Returns the saved (tidied) text or null. */
export const saveMyContact = (contactInfo) =>
  api('/account/contact', { method: 'PUT', body: { contact_info: contactInfo } }).then((d) => d.contact_info)
