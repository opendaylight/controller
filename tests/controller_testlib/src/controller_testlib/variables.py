#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#
# These variables are considered global and immutable, so their names are in ALL_CAPS.
#

import importlib
import logging
from typing import List

from pydantic_settings import BaseSettings

log = logging.getLogger(__name__)

# Module a test project provides to override the defaults below. It has to
# expose a `variables` instance of a subclass of ControllerVariables.
PROJECT_VARIABLES_MODULE = "libraries.variables"


class ControllerVariables(BaseSettings):
    """
    Defines the global test settings the controller test library relies on,
    which can be overridden by environment variables.
    """

    ODL_IP: str = "127.0.0.1"
    KARAF_LOG_LEVEL: str = "INFO"
    # Java heap for an ODL instance started on its own.
    CONTROLLER_MAX_MEM: str = "8G"
    # Seconds to wait for a started ODL to report it is ready.
    ODL_READY_TIMEOUT: int = 600
    MAX_VISUAL_DIFF_LOG_SIZE: int = 10000

    # Loopback aliases, one per ODL cluster member. 127.0.0.x all route to the
    # local host on Linux without any extra network configuration, letting
    # each member bind the same ports (Karaf SSH, RESTCONF, ...) on its own
    # address instead of clashing on 0.0.0.0. Member 1 shares ODL_IP so
    # single-node and cluster runs address node 1 identically.
    CLUSTER_MEMBER_IPS: List[str] = ["127.0.0.1", "127.0.0.2", "127.0.0.3"]


class LazyVariables:
    """Settings of the test project currently running, resolved on first use.

    A test library installed as a package cannot import the settings of the
    project using it by relative path. Instead, on first attribute access,
    this imports the project's own settings module and serves its values,
    so a project overriding a default (e.g. a different RESTCONF port) is
    honoured inside the library code too. Without such a module (e.g. the
    library imported on its own), the defaults of the given class are used.

    Resolving lazily, rather than at import, lets the project's settings
    module itself import from the library without a circular import failure.
    """

    def __init__(self, fallback_cls: type[BaseSettings]):
        self._fallback_cls = fallback_cls
        self._resolved = None

    def _resolve(self) -> BaseSettings:
        if self._resolved is None:
            try:
                module = importlib.import_module(PROJECT_VARIABLES_MODULE)
            except ModuleNotFoundError as e:
                # Only a missing project module means "no overrides"; any
                # other missing import inside it is a real error.
                package = PROJECT_VARIABLES_MODULE.rpartition(".")[0]
                if e.name not in (package, PROJECT_VARIABLES_MODULE):
                    raise
                log.warning(
                    f"{PROJECT_VARIABLES_MODULE} not found, using "
                    f"{self._fallback_cls.__name__} defaults"
                )
                self._resolved = self._fallback_cls()
            else:
                self._resolved = module.variables
        return self._resolved

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._resolve(), name)


variables = LazyVariables(ControllerVariables)
