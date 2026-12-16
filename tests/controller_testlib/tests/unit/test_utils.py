#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#

import pytest

from controller_testlib import infra
from controller_testlib import norm_json
from controller_testlib import utils


def build_flaky_function(failures: int, result: str = "done"):
    """Returns a function failing the first `failures` calls."""
    calls = {"count": 0}

    def flaky():
        calls["count"] += 1
        if calls["count"] <= failures:
            raise AssertionError(f"failure {calls['count']}")
        return result

    return flaky, calls


def test_wait_until_function_pass_retries_until_success():
    flaky, calls = build_flaky_function(2)
    assert utils.wait_until_function_pass(5, 0, flaky) == "done"
    assert calls["count"] == 3


def test_wait_until_function_pass_gives_up():
    flaky, _ = build_flaky_function(10)
    with pytest.raises(AssertionError):
        utils.wait_until_function_pass(3, 0, flaky)


def test_custom_validator_reports_last_error():
    flaky, _ = build_flaky_function(10)
    with pytest.raises(AssertionError, match="failure 3"):
        utils.wait_until_function_returns_value_with_custom_value_validator(
            3, 0, lambda value: True, flaky
        )


def test_truncate_long_text():
    assert utils.truncate_long_text("short", 10) == "short"
    assert utils.truncate_long_text("x" * 20, 10).startswith("x" * 10)
    assert len(utils.truncate_long_text("x" * 20, 10)) > 10


def test_verify_jsons_match_ignores_order_and_volatiles():
    utils.verify_jsons_match(
        '{"b": [2, 1], "a": {"id": 1, "time": 5}}',
        '{"a": {"time": 9, "id": 1}, "b": [1, 2]}',
        volatiles_list=["time"],
    )


def test_verify_jsons_match_reports_difference():
    with pytest.raises(AssertionError):
        utils.verify_jsons_match('{"a": 1}', '{"a": 2}')


def test_normalize_json_resorts_after_masking_volatiles():
    first = norm_json.normalize_json_text(
        '[{"id": 2, "time": 1}, {"id": 1, "time": 2}]',
        keys_with_volatiles=["time"],
    )
    second = norm_json.normalize_json_text(
        '[{"id": 1, "time": 7}, {"id": 2, "time": 3}]',
        keys_with_volatiles=["time"],
    )
    assert first == second


def test_shell_raises_on_failure_when_requested():
    with pytest.raises(AssertionError):
        infra.shell("false", check_rc=True)
    rc, stdout = infra.shell("echo hello")
    assert rc == 0
    assert stdout.strip() == "hello"


def test_verify_process_did_not_stop_immediately_detects_running_process():
    process = infra.shell("sleep 5", run_in_background=True)
    try:
        utils.verify_process_did_not_stop_immediately(
            process.pid, retry_count=2, interval=0
        )
    finally:
        process.kill()
        process.wait()
