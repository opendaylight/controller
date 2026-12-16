#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#

import logging
import pytest


from controller_testlib import infra
from libraries.variables import variables

pytest_plugins = ["controller_testlib.fixtures"]

KARAF_LOG_LEVEL = variables.KARAF_LOG_LEVEL
ODL_FEATURES = [
    "odl-clustering-test-app"
]

log = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def preconditions():
    """Fixture for basic test session setup.

    It handles setting features to be installed, starting karaf, etc.

    Args:
        None

    Returns:
        None
    """
    try:
        infra.start_odl_with_features(ODL_FEATURES)
        # This is a functional check of clustering itself, rather than a generic
        # "system ready" log message.
        infra.wait_for_shard_ready(timeout=580)
        infra.execute_karaf_command(f"log:set {KARAF_LOG_LEVEL}")
        yield
    finally:
        infra.shell("kill $(pgrep -f org.apache.karaf.main.[M]ain | grep -v ^$$\\$)")
