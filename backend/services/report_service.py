import math
from typing import Protocol

from core.constants import OWNER_TRANSITIONS
from core.errors import AppError
from schemas.reports import ReportCreate, ReportQuery, ReportUpdate, _contains_answer
from services.photo_service import PhotoStorage, process_image


class ReportNotFound(AppError):
    def __init__(self):
        super().__init__(404, "report_not_found", "Report not found.")


class NotYourReport(AppError):
    def __init__(self):
        super().__init__(403, "forbidden", "You can only change your own reports.")


class InvalidStatusChange(AppError):
    def __init__(self, current: str, wanted: str):
        super().__init__(
            409, "invalid_status_change", f"A {current.replace('_', ' ')} report cannot be changed to {wanted}."
        )


class NotEditable(AppError):
    def __init__(self):
        super().__init__(
            409, "report_not_editable", "Only open reports can be edited. Reopen it first if it was closed."
        )


def _invalid(field: str, message: str) -> AppError:
    err = AppError(422, "validation_error", "Some fields are invalid.")
    err.fields = [{"field": field, "message": message}]
    return err


class ReportStore(Protocol):
    def create(self, *, owner_id: int, data: dict) -> dict: ...
    def get(self, report_id: int) -> dict | None: ...
    def list(
        self, *, filters: dict, page: int, page_size: int, owner_id: int | None = None
    ) -> tuple[list[dict], int]: ...
    def update_fields(self, *, report_id: int, owner_id: int, fields: dict) -> dict | None: ...
    def change_status(
        self, *, report_id: int, owner_id: int, new_status: str, allowed_from: set[str]
    ) -> dict | None: ...
    def set_photo(self, *, report_id: int, owner_id: int, photo_path: str | None) -> bool: ...
    def list_candidates(self, *, report_type: str, exclude_user_id: int, limit: int) -> list[dict]: ...


def summary(row: dict) -> dict:
    return {
        k: row[k]
        for k in (
            "id",
            "report_type",
            "title",
            "category",
            "description",
            "location",
            "event_date",
            "status",
            "created_at",
        )
    } | {"has_photo": bool(row.get("photo_path"))}


def detail(row: dict, viewer: dict | None) -> dict:
    is_owner = viewer is not None and viewer["id"] == row["user_id"]
    out = summary(row) | {
        "distinguishing_details": row.get("distinguishing_details"),
        "updated_at": row["updated_at"],
        "resolved_at": row.get("resolved_at"),
        "is_owner": is_owner,
    }
    out["private_verification_detail"] = row.get("private_verification_detail") if is_owner else None
    out["verification_question"] = row.get("verification_question")
    return out


FILTER_KEYS = ("q", "type", "category", "location", "status", "since")


class ReportService:
    def __init__(self, store: ReportStore, photos: PhotoStorage):
        self.store, self.photos = store, photos

    def _page(self, query: ReportQuery, *, owner_id: int | None = None) -> dict:
        filters = {k: getattr(query, k) for k in FILTER_KEYS}
        rows, total = self.store.list(filters=filters, page=query.page, page_size=query.page_size, owner_id=owner_id)
        return {
            "items": [summary(r) for r in rows],
            "page": query.page,
            "page_size": query.page_size,
            "total": total,
            "total_pages": math.ceil(total / query.page_size),
        }

    def list_public(self, query: ReportQuery) -> dict:
        return self._page(query)

    def list_mine(self, user: dict, query: ReportQuery) -> dict:
        return self._page(query, owner_id=user["id"])

    def _visible(self, report_id: int, viewer: dict | None) -> dict:
        row = self.store.get(report_id)
        if row is None or (row["status"] == "closed" and (viewer is None or viewer["id"] != row["user_id"])):
            raise ReportNotFound()
        return row

    def get(self, report_id: int, viewer: dict | None) -> dict:
        return detail(self._visible(report_id, viewer), viewer)

    def _owned(self, report_id: int, user: dict) -> dict:
        row = self._visible(report_id, user)
        if row["user_id"] != user["id"]:
            raise NotYourReport()
        return row

    def create(self, user: dict, body: ReportCreate) -> dict:
        row = self.store.create(owner_id=user["id"], data=body.model_dump())
        return detail(row, user)

    def update(self, user: dict, report_id: int, body: ReportUpdate) -> dict:
        current = self._owned(report_id, user)
        if current["status"] not in ("open", "claim_pending"):
            raise NotEditable()
        fields = body.model_dump(exclude_unset=True)
        if fields.get("verification_question") and current["report_type"] == "lost":
            raise _invalid("verification_question", "The verification question is only for found reports.")
        question = fields.get("verification_question", current.get("verification_question"))
        answer = fields.get("private_verification_detail", current.get("private_verification_detail"))
        if question and answer and _contains_answer(question, answer):
            raise _invalid("verification_question", "The verification question must not contain the private answer.")
        if "private_verification_detail" in fields:
            if current["report_type"] == "lost" and fields["private_verification_detail"]:
                raise _invalid("private_verification_detail", "The private detail is only for found reports.")
            if current["report_type"] == "found" and not fields["private_verification_detail"]:
                raise _invalid("private_verification_detail", "A found report needs a private detail.")
        updated = self.store.update_fields(report_id=report_id, owner_id=user["id"], fields=fields)
        if updated is None:
            raise ReportNotFound()
        return detail(updated, user)

    def change_status(self, user: dict, report_id: int, new_status: str) -> dict:
        current = self._owned(report_id, user)
        allowed_from = {s for s, targets in OWNER_TRANSITIONS.items() if new_status in targets}
        if current["status"] not in allowed_from:
            raise InvalidStatusChange(current["status"], new_status)
        updated = self.store.change_status(
            report_id=report_id, owner_id=user["id"], new_status=new_status, allowed_from=allowed_from
        )
        if updated is None:
            raise InvalidStatusChange(self.store.get(report_id)["status"], new_status)
        return detail(updated, user)

    def set_photo(self, user: dict, report_id: int, data: bytes) -> dict:
        current = self._owned(report_id, user)
        if current["status"] in ("resolved", "closed"):
            raise NotEditable()
        jpeg = process_image(data)
        new_name = self.photos.save(jpeg)
        try:
            saved = self.store.set_photo(report_id=report_id, owner_id=user["id"], photo_path=new_name)
        except Exception:
            self.photos.delete(new_name)
            raise
        if not saved:
            self.photos.delete(new_name)
            raise ReportNotFound()
        self.photos.delete(current.get("photo_path"))
        return detail(self.store.get(report_id), user)

    def remove_photo(self, user: dict, report_id: int) -> dict:
        current = self._owned(report_id, user)
        if current["status"] in ("resolved", "closed"):
            raise NotEditable()
        self.store.set_photo(report_id=report_id, owner_id=user["id"], photo_path=None)
        self.photos.delete(current.get("photo_path"))
        return detail(self.store.get(report_id), user)

    def photo_file(self, report_id: int, viewer: dict | None):
        row = self._visible(report_id, viewer)
        path = self.photos.path_for(row.get("photo_path"))
        if path is None:
            raise ReportNotFound()
        return path
