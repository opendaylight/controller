#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#
"""Checks the shared integration fixtures in a throwaway pytest run.

Calls that would reach a shell or a Karaf instance are replaced by fakes
that record what they were asked to do, so no ODL is needed.
"""

import pytest

from controller_testlib import infra

PLUGIN_CONFTEST = 'pytest_plugins = ["controller_testlib.fixtures"]\n'


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Records the infra calls the fixtures make instead of running them."""
    recorded: list[tuple] = []

    def _record(name):
        return lambda *args, **kwargs: recorded.append((name, args, kwargs))

    for name in (
        "shell",
        "start_odl_with_features",
        "wait_for_odl_ready",
        "execute_karaf_command",
        "stop_all_karaf_instances",
        "log_message_to_karaf",
    ):
        monkeypatch.setattr(infra, name, _record(name))
    return recorded


def run_inner_session(pytester: pytest.Pytester, conftest: str, test_code: str, *args):
    """Runs the given test code in a pytest session loading the plugin."""
    pytester.makeconftest(PLUGIN_CONFTEST + conftest)
    pytester.makepyfile(test_code)
    return pytester.runpytest_inprocess("-p", "no:cacheprovider", *args)


def test_workspace_is_initialized_without_requesting_it(pytester, calls):
    result = run_inner_session(pytester, "", "def test_x(): pass\n")
    result.assert_outcomes(passed=1)
    assert ("shell", ("rm -rf tmp && mkdir tmp",), {}) in calls


def test_odl_standalone_uses_overridden_features_and_always_stops(pytester, calls):
    conftest = (
        "import pytest\n"
        "@pytest.fixture(scope='session')\n"
        "def odl_features():\n"
        "    return ['odl-feature-a', 'odl-feature-b']\n"
    )
    result = run_inner_session(
        pytester, conftest, "def test_x(odl_standalone): pass\n"
    )
    result.assert_outcomes(passed=1)
    odl_calls = [c for c in calls if c[0] != "shell" and c[0] != "log_message_to_karaf"]
    assert [c[0] for c in odl_calls] == [
        "start_odl_with_features",
        "wait_for_odl_ready",
        "execute_karaf_command",
        "stop_all_karaf_instances",
    ]
    assert odl_calls[0][1] == (["odl-feature-a", "odl-feature-b"],)


def test_odl_standalone_stops_karaf_when_start_fails(pytester, calls, monkeypatch):
    def _fail(*args, **kwargs):
        raise AssertionError("ODL did not become ready")

    monkeypatch.setattr(infra, "wait_for_odl_ready", _fail)
    result = run_inner_session(pytester, "", "def test_x(odl_standalone): pass\n")
    result.assert_outcomes(errors=1)
    assert calls[-1][0] == "stop_all_karaf_instances"


def test_markers_are_logged_to_every_active_host(pytester, calls):
    conftest = (
        "import pytest\n"
        "@pytest.fixture(scope='session')\n"
        "def get_active_karaf_hosts():\n"
        "    return lambda: ['10.0.0.1', '10.0.0.2']\n"
    )
    test_code = "class TestSuite:\n    def test_case(self):\n        pass\n"
    result = run_inner_session(pytester, conftest, test_code)
    result.assert_outcomes(passed=1)
    logged = [(c[1][0], c[2]["host"]) for c in calls if c[0] == "log_message_to_karaf"]
    assert logged == [
        ("Starting suite TestSuite", "10.0.0.1"),
        ("Starting suite TestSuite", "10.0.0.2"),
        ("Starting test TestSuite.test_case", "10.0.0.1"),
        ("Starting test TestSuite.test_case", "10.0.0.2"),
        ("End of test TestSuite.test_case", "10.0.0.1"),
        ("End of test TestSuite.test_case", "10.0.0.2"),
        ("End of suite TestSuite", "10.0.0.1"),
        ("End of suite TestSuite", "10.0.0.2"),
    ]


def test_markers_name_module_for_test_without_class(pytester, calls):
    result = run_inner_session(pytester, "", "def test_plain(): pass\n")
    result.assert_outcomes(passed=1)
    messages = [c[1][0] for c in calls if c[0] == "log_message_to_karaf"]
    assert "Starting test test_markers_name_module_for_test_without_class.test_plain" in messages


@pytest.mark.parametrize(
    "options, tags, expected",
    [
        ((), None, True),
        (("--step-include", "smoke"), "smoke", True),
        (("--step-include", "smoke"), ["slow", "smoke"], True),
        (("--step-include", "smoke"), "slow", False),
        (("--step-exclude", "slow"), ["slow", "smoke"], False),
        (("--step-exclude", "slow"), None, True),
    ],
)
def test_step_tag_checker_applies_options(pytester, calls, options, tags, expected):
    test_code = (
        "def test_x(step_tag_checker):\n"
        f"    assert step_tag_checker({tags!r}) is {expected}\n"
    )
    result = run_inner_session(pytester, "", test_code, *options)
    result.assert_outcomes(passed=1)


def test_allure_step_logs_markers_and_runs_body(pytester, calls):
    test_code = (
        "import logging\n"
        "def test_x(allure_step_with_separate_logging):\n"
        "    with allure_step_with_separate_logging('Do work'):\n"
        "        logging.getLogger().warning('inside')\n"
    )
    result = run_inner_session(pytester, "", test_code)
    result.assert_outcomes(passed=1)
    messages = [c[1][0] for c in calls if c[0] == "log_message_to_karaf"]
    assert "Starting step: Do work" in messages
    assert "End of step: Do work" in messages
