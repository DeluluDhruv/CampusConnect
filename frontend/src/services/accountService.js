import { api } from './apiClient.js'

export const getMyContact = ({ signal } = {}) => api('/account/contact', { signal }).then((d) => d.contact_info)

export const saveMyContact = (contactInfo) =>
  api('/account/contact', { method: 'PUT', body: { contact_info: contactInfo } }).then((d) => d.contact_info)
