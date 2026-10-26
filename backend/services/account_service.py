from typing import Protocol

from schemas.account import ContactUpdate


class AccountStore(Protocol):
    def get_contact(self, user_id: int) -> str | None: ...
    def set_contact(self, user_id: int, contact_info: str | None) -> None: ...


class AccountService:
    def __init__(self, store: AccountStore):
        self.store = store

    def get_contact(self, user: dict) -> dict:
        return {"contact_info": self.store.get_contact(user["id"])}

    def set_contact(self, user: dict, body: ContactUpdate) -> dict:
        self.store.set_contact(user["id"], body.contact_info)
        return {"contact_info": body.contact_info}
