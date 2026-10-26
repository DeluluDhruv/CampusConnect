CATEGORIES = [
    "Electronics",
    "ID / Cards",
    "Books / Notes",
    "Bags / Wallets",
    "Keys",
    "Clothing / Accessories",
    "Water bottles / Lunch boxes",
    "Other",
]

LOCATIONS = [
    "Library",
    "Canteen",
    "Hostel area",
    "Main gate",
    "Classroom block",
    "Computer lab",
    "Sports ground",
    "Parking",
]

REPORT_TYPES = ("lost", "found")
REPORT_STATUSES = ("open", "claim_pending", "resolved", "closed")

OWNER_TRANSITIONS = {
    "open": {"resolved", "closed"},
    "closed": {"open"},
    "resolved": set(),
    "claim_pending": set(),
}

SINCE_DAYS = (7, 30, 90)
DEFAULT_PAGE_SIZE = 12
MAX_PAGE_SIZE = 50
MAX_SEARCH_WORDS = 5
