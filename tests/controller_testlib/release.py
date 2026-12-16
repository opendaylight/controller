#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#
"""Builds, installs and publishes a shared PyTest library package.

Commands:
    build       Builds the wheel and sdist into an output directory. The
                release part of the version comes from the Maven project
                version, the devN part from the package metadata; devN is
                dropped when the Maven version is not a SNAPSHOT.
    install     Installs the built wheel into the running environment,
                replacing an installed copy of the same version, and checks
                that all dependencies are consistent.
    publish     Uploads every built file whose version is not yet in the
                package index, skipping those already there.

Only the standard library is used, so it runs before anything is installed.
"""

import argparse
import base64
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

POM_NS = {"m": "http://maven.apache.org/POM/4.0.0"}
VERSION_LINE = re.compile(r'^version\s*=\s*"([^"]+)"\s*$', re.MULTILINE)
DEV_SUFFIX = re.compile(r"\.dev(\d+)$")
# Wheel: {name}-{version}-{python tag}-...whl, sdist: {name}-{version}.tar.gz
DIST_FILE = re.compile(r"^(?P<name>[^-]+)-(?P<version>[^-]+?)(-.+\.whl|\.tar\.gz)$")


def read_pom_version(pom: Path) -> str:
    """Returns the version of the Maven project itself, not of its parent."""
    version = ET.parse(pom).getroot().find("m:version", POM_NS)
    if version is None or not version.text:
        sys.exit(f"No project <version> found in {pom}")
    return version.text.strip()


def read_pyproject_version(project: Path) -> str:
    match = VERSION_LINE.search((project / "pyproject.toml").read_text())
    if not match:
        sys.exit(f"No static version found in {project / 'pyproject.toml'}")
    return match.group(1)


def compute_version(pom_version: str, pyproject_version: str) -> str:
    """Combines the Maven version with the devN counter of the package.

    "14.0.5-SNAPSHOT" with "14.0.5.dev3" gives "14.0.5.dev3"; the released
    "14.0.5" gives "14.0.5".
    """
    if not pom_version.endswith("-SNAPSHOT"):
        return pom_version
    dev = DEV_SUFFIX.search(pyproject_version)
    if not dev:
        sys.exit(
            f"pyproject.toml version {pyproject_version} has to end with .devN "
            "while the Maven project version is a SNAPSHOT"
        )
    return f"{pom_version.removesuffix('-SNAPSHOT')}.dev{dev.group(1)}"


def build(args: argparse.Namespace):
    project = args.project.resolve()
    version = compute_version(
        read_pom_version(args.pom), read_pyproject_version(project)
    )
    outdir = args.outdir.resolve()
    shutil.rmtree(outdir, ignore_errors=True)
    print(f"Building {project.name} {version} into {outdir}")
    # Build from a copy, so the version can be set without touching sources.
    with tempfile.TemporaryDirectory() as tmp:
        staged = Path(tmp) / project.name
        shutil.copytree(
            project,
            staged,
            ignore=shutil.ignore_patterns(
                "build", "dist", "*.egg-info", "__pycache__", ".pytest_cache"
            ),
        )
        pyproject = staged / "pyproject.toml"
        pyproject.write_text(
            VERSION_LINE.sub(f'version = "{version}"', pyproject.read_text(), 1)
        )
        subprocess.run(
            [sys.executable, "-m", "build", "--outdir", str(outdir), str(staged)],
            check=True,
        )


def install(args: argparse.Namespace):
    wheels = sorted(args.dist.glob("*.whl")) if args.dist.is_dir() else []
    if len(wheels) != 1:
        sys.exit(
            f"Expected exactly one wheel in {args.dist}, found {len(wheels)}; "
            "build it first (tox -e build)"
        )
    pip = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
    # Pulls in any dependency not installed yet, then replaces the library
    # itself even when a copy with the same dev version is installed already.
    subprocess.run([*pip, str(wheels[0])], check=True)
    subprocess.run([*pip, "--force-reinstall", "--no-deps", str(wheels[0])], check=True)
    subprocess.run([sys.executable, "-m", "pip", "check"], check=True)


def is_published(index_url: str, name: str, file_name: str) -> bool:
    """Checks the PEP 503 simple index page of the project for the file."""
    url = f"{index_url.rstrip('/')}/{name}/"
    request = urllib.request.Request(url)
    # A repository without anonymous read access needs the upload credentials.
    user, password = os.environ.get("TWINE_USERNAME"), os.environ.get("TWINE_PASSWORD")
    if user and password:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        request.add_header("Authorization", f"Basic {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            page = response.read().decode()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise
    return f">{file_name}<" in page or f"/{file_name}#" in page


def publish(args: argparse.Namespace):
    repository_url = os.environ.get("TWINE_REPOSITORY_URL")
    if not repository_url:
        sys.exit("TWINE_REPOSITORY_URL is not set")
    index_url = os.environ.get(
        "TESTLIB_SIMPLE_INDEX_URL", f"{repository_url.rstrip('/')}/simple/"
    )
    for url in (repository_url, index_url):
        if not url.startswith("https://"):
            print(
                f"WARNING: {url} is not HTTPS, credentials and packages are "
                "sent unencrypted"
            )
    files = sorted(p for p in args.dist.iterdir() if DIST_FILE.match(p.name))
    if not files:
        sys.exit(f"Nothing to publish in {args.dist}")
    to_upload = []
    for path in files:
        name = DIST_FILE.match(path.name).group("name").replace("_", "-").lower()
        if is_published(index_url, name, path.name):
            print(f"{path.name} is already in {index_url}, skipping it")
        else:
            to_upload.append(str(path))
    if not to_upload:
        return
    subprocess.run([sys.executable, "-m", "twine", "check", *to_upload], check=True)
    subprocess.run(
        [sys.executable, "-m", "twine", "upload", "--non-interactive", *to_upload],
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    build_cmd = commands.add_parser("build")
    build_cmd.add_argument("--project", type=Path, required=True)
    build_cmd.add_argument("--pom", type=Path, required=True)
    build_cmd.add_argument("--outdir", type=Path, required=True)
    build_cmd.set_defaults(func=build)

    install_cmd = commands.add_parser("install")
    install_cmd.add_argument("--dist", type=Path, required=True)
    install_cmd.set_defaults(func=install)

    publish_cmd = commands.add_parser("publish")
    publish_cmd.add_argument("--dist", type=Path, required=True)
    publish_cmd.set_defaults(func=publish)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
