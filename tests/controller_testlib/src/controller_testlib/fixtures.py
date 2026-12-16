#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#
"""Pytest fixtures and hooks shared by the ODL integration suites.

A test project activates them from its root conftest.py with
``pytest_plugins = ["controller_testlib.fixtures"]``. Nothing here runs
unless a project does so.

Projects adjust them by overriding, in their own conftest.py, the small
fixtures that provide the Karaf features to start ODL with and the list of
Karaf instances markers are logged to.
"""

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
import io
import logging
from typing import ContextManager

import allure
import pytest

from controller_testlib import infra
from controller_testlib.variables import variables

log = logging.getLogger(__name__)


def pytest_addoption(parser: pytest.Parser):
    """Adds the step tag selection options to pytest."""
    parser.addoption(
        "--step-include",
        action="store",
        default=None,
        help="Comma-separated list of step tags to run",
    )
    parser.addoption(
        "--step-exclude",
        action="store",
        default=None,
        help="Comma-separated list of step tags to skip",
    )


def pytest_configure(config: pytest.Config):
    """Makes step logging outside fixtures use the `log_format` ini option."""
    infra.set_log_step_format(config.getini("log_format"))


@pytest.fixture(scope="session")
def get_active_karaf_hosts() -> Callable[[], list[str]]:
    """Provides a function listing the Karaf instances currently under test.

    The function is called each time markers are logged, so a project
    running a cluster can return every member once the cluster is up.
    Defaults to the single standalone instance.

    Returns:
        Callable[[], list[str]]: Function returning the Karaf host addresses.
    """
    return lambda: [variables.ODL_IP]


@pytest.fixture
def allure_step_with_separate_logging(
    request: pytest.FixtureRequest,
    get_active_karaf_hosts: Callable[[], list[str]],
) -> Callable[[str], ContextManager[None]]:
    """Provides a context manager for Allure steps with separate logging.

    Each step gets its own log attachment in the Allure report, and its
    start and end are logged to every active Karaf instance.

    Args:
        request (FixtureRequest): Request fixture for accessing test context.
        get_active_karaf_hosts (Callable): Function listing Karaf hosts.

    Returns:
        Callable: context manager for allure step with separate logging.
    """

    @contextmanager
    def _log_step(title: str) -> Generator[any, None, None]:
        log_capture_string = io.StringIO()
        handler = logging.StreamHandler(log_capture_string)
        handler.setFormatter(logging.Formatter(request.config.getini("log_format")))

        root_logger = logging.getLogger()
        root_logger.addHandler(handler)

        hosts = get_active_karaf_hosts()
        try:
            with allure.step(title) as allure_step:
                for host in hosts:
                    infra.log_message_to_karaf(f"Starting step: {title}", host=host)
                yield allure_step
        finally:
            for host in hosts:
                infra.log_message_to_karaf(f"End of step: {title}", host=host)
            root_logger.removeHandler(handler)
            log_contents = log_capture_string.getvalue()
            if log_contents:
                allure.attach(
                    log_contents,
                    name=f"Logs for '{title}'",
                    attachment_type=allure.attachment_type.TEXT,
                )

    return _log_step


@pytest.fixture
def step_tag_checker(
    request: pytest.FixtureRequest,
) -> Callable[[str | list[str] | None], bool]:
    """Provides a function deciding whether a tagged step should run.

    Reads the --step-include and --step-exclude command-line options:

    1. If --step-include is used, the step must match one of its tags.
    2. If --step-exclude is used, the step must not match any of its tags.

    Args:
        request (FixtureRequest): Request fixture for accessing test context.

    Returns:
        Callable: Function taking a tag or list of tags, returning True when
            the step should run.
    """
    include_str = request.config.getoption("--step-include")
    exclude_str = request.config.getoption("--step-exclude")

    include_tags = set(include_str.split(",")) if include_str else set()
    exclude_tags = set(exclude_str.split(",")) if exclude_str else set()

    def _should_run_step(tags: str | list[str] | None) -> bool:
        if not tags:
            step_tags = set()
        elif isinstance(tags, str):
            step_tags = {tags}
        else:
            step_tags = set(tags)
        if not exclude_tags.isdisjoint(step_tags):
            return False
        if include_tags and include_tags.isdisjoint(step_tags):
            return False
        return True

    return _should_run_step


@pytest.fixture(scope="session", autouse=True)
def initialize_workspace():
    """Recreates an empty tmp directory and makes sure results exists.

    Runs once per session, whichever ODL topology the session uses.
    """
    infra.shell("rm -rf tmp && mkdir tmp")
    infra.shell("ls results || mkdir results")


@pytest.fixture(scope="session")
def odl_features() -> list[str]:
    """Karaf features a standalone ODL is started with.

    Projects override this with the features their suites need.

    Returns:
        list[str]: Karaf feature names.
    """
    return ["odl-infrautils-ready"]


@pytest.fixture(scope="session")
def odl_standalone(odl_features: list[str]) -> Iterator[None]:
    """Runs a single ODL instance for the whole session.

    Starts Karaf with the requested features, waits until ODL reports it is
    ready, sets the configured Karaf log level and stops every Karaf
    instance at the end of the session, also when the start fails.

    Args:
        odl_features (list[str]): Karaf features to install.

    Yields:
        None
    """
    try:
        infra.start_odl_with_features(odl_features)
        infra.wait_for_odl_ready(timeout=variables.ODL_READY_TIMEOUT)
        infra.execute_karaf_command(f"log:set {variables.KARAF_LOG_LEVEL}")
        yield
    finally:
        infra.stop_all_karaf_instances()


def _get_test_context_name(request: pytest.FixtureRequest) -> str:
    """Returns the class name of the test, or its module name without one."""
    return request.cls.__name__ if request.cls else request.module.__name__


@pytest.fixture(scope="class", autouse=True)
def log_test_suite_start_end_to_karaf(
    request: pytest.FixtureRequest,
    get_active_karaf_hosts: Callable[[], list[str]],
) -> Iterator[None]:
    """Logs suite start and end markers to every active Karaf instance.

    Args:
        request (FixtureRequest): Request fixture for accessing test context.
        get_active_karaf_hosts (Callable): Function listing Karaf hosts.

    Yields:
        None
    """
    suite_name = _get_test_context_name(request)
    hosts = get_active_karaf_hosts()
    for host in hosts:
        infra.log_message_to_karaf(f"Starting suite {suite_name}", host=host)
    yield
    for host in hosts:
        infra.log_message_to_karaf(f"End of suite {suite_name}", host=host)


@pytest.fixture(scope="function", autouse=True)
def log_test_case_start_end_to_karaf(
    request: pytest.FixtureRequest,
    get_active_karaf_hosts: Callable[[], list[str]],
) -> Iterator[None]:
    """Logs test case start and end markers to every active Karaf instance.

    Args:
        request (FixtureRequest): Request fixture for accessing test context.
        get_active_karaf_hosts (Callable): Function listing Karaf hosts.

    Yields:
        None
    """
    test_name = f"{_get_test_context_name(request)}.{request.node.name}"
    hosts = get_active_karaf_hosts()
    for host in hosts:
        infra.log_message_to_karaf(f"Starting test {test_name}", host=host)
    yield
    for host in hosts:
        infra.log_message_to_karaf(f"End of test {test_name}", host=host)
