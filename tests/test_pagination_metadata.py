from app.api.v1.endpoints.pagination import pagination_metadata


def test_pagination_metadata_reports_next_offset_when_more_rows_exist():
    assert pagination_metadata(45, 20, 0, 20) == {
        "total": 45,
        "limit": 20,
        "offset": 0,
        "next": 20,
        "has_more": True,
    }


def test_pagination_metadata_uses_returned_count_to_detect_last_page():
    assert pagination_metadata(45, 20, 40, 5) == {
        "total": 45,
        "limit": 20,
        "offset": 40,
        "next": None,
        "has_more": False,
    }


def test_pagination_metadata_handles_unknown_total():
    assert pagination_metadata(None, 20, 40, 20) == {
        "total": None,
        "limit": 20,
        "offset": 40,
        "next": 60,
        "has_more": True,
    }


def test_pagination_metadata_handles_empty_page():
    assert pagination_metadata(0, 20, 0, 0) == {
        "total": 0,
        "limit": 20,
        "offset": 0,
        "next": None,
        "has_more": False,
    }
