from pydantic import BaseModel


class PaginationMetadata(BaseModel):
    total: int | None = None
    limit: int
    offset: int
    next: int | None = None
    has_more: bool


def pagination_metadata(
    total: int | None,
    limit: int,
    offset: int,
    returned: int | None = None,
) -> dict[str, int | bool | None]:
    page_size = returned if returned is not None else limit
    has_more = page_size > 0 and (total is None or offset + page_size < total)
    next_offset = offset + page_size if has_more else None
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "next": next_offset,
        "has_more": has_more,
    }
