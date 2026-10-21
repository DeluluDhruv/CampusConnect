"""The account's private hand-over contact (Phase 10). No SQL and no HTTP here.

Why it exists: when a claim is APPROVED, the finder and the claimant need a way to arrange the hand-over. Each person may
add one short, optional line of contact details. It is private: only its owner can read it through this service, and the
claims service reveals it to the OTHER party of an approved claim and to nobody else.
"""
from typing import Protocol

from schemas.account import ContactUpdate


class AccountStore(Protocol):
    def get_contact(self, user_id: int) -> str | None: ...
    def set_contact(self, user_id: int, contact_info: str | None) -> None: ...


class AccountService:
    def __init__(self, store: AccountStore):
        self.store = store

    def get_contact(self, user: dict) -> dict:
        """Only ever reads the logged-in user's own contact (the id comes from the session)."""
        return {"contact_info": self.store.get_contact(user["id"])}

    def set_contact(self, user: dict, body: ContactUpdate) -> dict:
        self.store.set_contact(user["id"], body.contact_info)
        return {"contact_info": body.contact_info}
