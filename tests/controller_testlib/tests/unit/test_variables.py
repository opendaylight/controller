#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#

import sys
import types

import pytest

from controller_testlib import variables as variables_module
from controller_testlib.variables import ControllerVariables, LazyVariables


def install_project_module(monkeypatch, module_name: str, settings):
    """Makes `settings` importable as the test project's settings module."""
    package_name = module_name.split(".")[0]
    package = types.ModuleType(package_name)
    package.__path__ = []
    module = types.ModuleType(module_name)
    module.variables = settings
    monkeypatch.setitem(sys.modules, package_name, package)
    monkeypatch.setitem(sys.modules, module_name, module)


def test_defaults_are_used_without_project_settings(monkeypatch):
    monkeypatch.setattr(
        variables_module, "PROJECT_VARIABLES_MODULE", "missing_project.variables"
    )
    lazy = LazyVariables(ControllerVariables)
    assert lazy.ODL_IP == "127.0.0.1"
    assert lazy.CONTROLLER_MAX_MEM == "8G"


def test_project_settings_override_defaults(monkeypatch):
    class ProjectVariables(ControllerVariables):
        CONTROLLER_MAX_MEM: str = "2G"
        PROJECT_ONLY: int = 7

    install_project_module(monkeypatch, "fake_project.variables", ProjectVariables())
    monkeypatch.setattr(
        variables_module, "PROJECT_VARIABLES_MODULE", "fake_project.variables"
    )
    lazy = LazyVariables(ControllerVariables)
    assert lazy.CONTROLLER_MAX_MEM == "2G"
    assert lazy.PROJECT_ONLY == 7
    assert lazy.ODL_IP == "127.0.0.1"


def test_environment_overrides_defaults(monkeypatch):
    monkeypatch.setenv("ODL_IP", "10.0.0.5")
    monkeypatch.setattr(
        variables_module, "PROJECT_VARIABLES_MODULE", "missing_project.variables"
    )
    assert LazyVariables(ControllerVariables).ODL_IP == "10.0.0.5"


def test_broken_project_settings_are_reported(monkeypatch, tmp_path):
    package = tmp_path / "broken_project"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "variables.py").write_text("import module_that_does_not_exist\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(
        variables_module, "PROJECT_VARIABLES_MODULE", "broken_project.variables"
    )
    with pytest.raises(ModuleNotFoundError, match="module_that_does_not_exist"):
        LazyVariables(ControllerVariables).ODL_IP
