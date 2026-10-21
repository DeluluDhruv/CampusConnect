// Allowed values for forms and filters. These MUST match backend/core/constants.py
// (a backend test fails if the two lists drift apart).

export const CATEGORIES = [
  'Electronics', 'ID / Cards', 'Books / Notes', 'Bags / Wallets',
  'Keys', 'Clothing / Accessories', 'Water bottles / Lunch boxes', 'Other',
]

export const LOCATIONS = [
  'Library', 'Canteen', 'Hostel area', 'Main gate', 'Classroom block',
  'Computer lab', 'Sports ground', 'Parking',
]

export const REPORT_TYPES = { lost: 'Lost', found: 'Found' }
export const STATUSES = { open: 'Open', claim_pending: 'Claim pending', resolved: 'Resolved', closed: 'Closed' }
export const CLAIM_STATUSES = { pending: 'Pending', approved: 'Approved', rejected: 'Rejected', withdrawn: 'Withdrawn' }
