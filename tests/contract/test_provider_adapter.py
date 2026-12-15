"""Check gateway result identity, ambiguity and cost parsing."""

import pytest

from ecommerce_product_image_creator.provider import (
    ProviderError,
    parse_query,
    parse_submission,
    transport_unknown,
)


def test_submission_and_query_states():
    assert parse_submission(200, {"task_id": "abc"}).state == "accepted"
    assert parse_submission(200, {}).state == "unknown"
    assert parse_submission(500, {"error": "secret"}).state == "unknown"
    assert (
        parse_query(
            200, {"data": {"task_id": "abc", "status": "NOT_START"}}, "abc"
        ).state
        == "pending"
    )
    assert (
        parse_query(
            200, {"data": {"task_id": "abc", "status": "IN_PROGRESS"}}, "abc"
        ).state
        == "running"
    )
    assert (
        parse_query(
            200,
            {
                "data": {
                    "task_id": "abc",
                    "status": "FAILURE",
                    "fail_reason": "Bearer SECRET",
                }
            },
            "abc",
        ).state
        == "failed"
    )
    assert "SECRET" not in repr(
        parse_query(
            200,
            {
                "data": {
                    "task_id": "abc",
                    "status": "FAILURE",
                    "fail_reason": "Bearer SECRET",
                }
            },
            "abc",
        )
    )
    assert (
        parse_query(
            200,
            {
                "data": {
                    "task_id": "abc",
                    "status": "SUCCESS",
                    "data": {"data": [{"url": "https://example.invalid/a?secret=x"}]},
                }
            },
            "abc",
        ).state
        == "succeeded"
    )
    assert (
        parse_query(
            200, {"data": {"task_id": "different", "status": "SUCCESS"}}, "abc"
        ).state
        == "unknown"
    )
    assert transport_unknown().state == "unknown"


def test_query_identifier_and_response_ambiguities():
    from ecommerce_product_image_creator.provider import build_query_path

    assert build_query_path("abc-1") == "/v1/images/tasks/abc-1"
    with pytest.raises(ProviderError):
        build_query_path("../secret")
    assert parse_submission(200, {"task_id": "one", "data": "two"}).state == "unknown"
    assert (
        parse_query(200, {"data": {"task_id": "abc", "status": []}}, "abc").state
        == "unknown"
    )
    result = parse_query(
        200,
        {
            "data": {
                "task_id": "abc",
                "status": "SUCCESS",
                "data": {
                    "data": [
                        {"url": "https://example.invalid/1"},
                        {"url": "https://example.invalid/2"},
                    ]
                },
            }
        },
        "abc",
    )
    assert (
        result.state == "succeeded"
        and len(result.image_urls) == 2
        and not result.result_available
    )
    assert "example.invalid" not in repr(result)


def test_cost_and_error_are_conservative():
    result = parse_query(
        200,
        {
            "code": "success",
            "data": {
                "task_id": "abc",
                "status": "SUCCESS",
                "cost": 0.15,
                "data": {
                    "data": [{"url": "https://example.invalid/?credential=secret"}]
                },
            },
        },
        "abc",
    )
    assert result.cost == 0.15 and result.result_available
    assert "secret" not in repr(result)
    assert (
        parse_query(
            200,
            {"data": {"task_id": "abc", "status": "SUCCESS", "cost": 10**1000}},
            "abc",
        ).cost
        is None
    )
    assert (
        parse_query(
            200,
            {"code": "failure", "data": {"task_id": "abc", "status": "SUCCESS"}},
            "abc",
        ).state
        == "unknown"
    )
