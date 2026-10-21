"""Allowed values shared by validation code. The frontend keeps matching lists in frontend/src/data/options.js
(a test fails if the two drift apart)."""

CATEGORIES = [
    "Electronics", "ID / Cards", "Books / Notes", "Bags / Wallets",
    "Keys", "Clothing / Accessories", "Water bottles / Lunch boxes", "Other",
]

LOCATIONS = [
    "Library", "Canteen", "Hostel area", "Main gate", "Classroom block",
    "Computer lab", "Sports ground", "Parking",
]

REPORT_TYPES = ("lost", "found")
REPORT_STATUSES = ("open", "claim_pending", "resolved", "closed")

# Which status changes the OWNER may make in Phase 5. "claim_pending" is reserved for the claims workflow
# (Phase 10), so the owner can neither set it nor leave it. "resolved" is final.
OWNER_TRANSITIONS = {
    "open": {"resolved", "closed"},
    "closed": {"open"},  # a withdrawn report can be reopened
    "resolved": set(),
    "claim_pending": set(),
}

SINCE_DAYS = (7, 30, 90)
DEFAULT_PAGE_SIZE = 12
MAX_PAGE_SIZE = 50
MAX_SEARCH_WORDS = 5
