"""Plan fresh Claude Code package installations from an approved local Git commit."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .adapters.claude_code import SKILL_ROOT, render
from .config import load_yaml
from .discovery import git, git_output, project_root
from .storage import checked, digest, slug

_REVISION = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_SKILL_FILE = b"SKILL.md"
_PARAMETER_FILE = b"parameters.json"
_FILE_LIMITS = {_SKILL_FILE: 128 * 1024, _PARAMETER_FILE: 64 * 1024}


@dataclass(frozen=True)
class PlannedFile:
    destination: Path
    contents: bytes

    @property
    def sha256(self) -> str:
        return digest(self.contents)


@dataclass(frozen=True)
class InstallationPlan:
    source: Path
    revision: str
    project: Path
    files: tuple[PlannedFile, ...]


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate parameter declaration key")
    return result


def _invalid_constant(value):
    raise ValueError("Invalid JSON constant in parameter declaration")


def _validate_parameters(data: bytes, name: str) -> None:
    try:
        declarations = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
    except (ValueError, RecursionError):
        raise ValueError(f"Invalid parameters.json for {name}") from None
    if not isinstance(declarations, dict) or any(
        not key.strip() or not isinstance(value, dict)
        for key, value in declarations.items()
    ):
        raise ValueError(f"Expected a parameter declaration map for {name}")
    for declaration in declarations.values():
        if declaration.get("type") != "string":
            raise ValueError(f"Unsupported parameter type for {name}: expected string")
        required = declaration.get("required")
        if required is not True and required is not False:
            raise ValueError(
                f"Invalid parameter required flag for {name}: expected boolean"
            )
        if "allowedValues" in declaration:
            allowed = declaration["allowedValues"]
            if not isinstance(allowed, list) or any(
                not isinstance(value, str) for value in allowed
            ):
                raise ValueError(
                    f"Invalid parameter allowedValues for {name}: expected strings"
                )


def _render_skill(data: bytes, name: str) -> bytes:
    data = data.replace(b"\r\n", b"\n")
    metadata, separator, body = data[4:].partition(b"\n---\n")
    if not data.startswith(b"---\n") or not separator or not body.strip():
        raise ValueError(f"Invalid skill document: {name}")
    try:
        body.decode("utf-8")
        header = load_yaml(metadata)
    except (ValueError, yaml.YAMLError, RecursionError):
        raise ValueError(f"Invalid UTF-8 or YAML in skill: {name}") from None
    if (
        not isinstance(header, dict)
        or set(header) != {"name", "description"}
        or header["name"] != name
        or not isinstance(header["description"], str)
        or not header["description"].strip()
    ):
        raise ValueError(f"Invalid skill metadata: {name}")
    if re.search(rb"!\s*`|`{3,}[ \t]*!", data):
        raise ValueError(f"Dynamic command syntax is unsupported: {name}")
    return render(data)


def _package(source: Path, tree: str, name: str) -> dict[bytes, bytes]:
    listing = git_output(source, "ls-tree", "-z", f"{tree}/{name}")
    if not listing:
        raise ValueError(f"Skill package is missing or empty: {name}")
    files = {}
    for entry in listing.rstrip(b"\0").split(b"\0"):
        metadata, filename = entry.split(b"\t", 1)
        mode, kind, blob = metadata.split(b" ")
        if filename not in _FILE_LIMITS or mode != b"100644" or kind != b"blob":
            raise ValueError(f"Unsupported file in skill package: {name}")
        if filename in files:
            raise ValueError(f"Duplicate file in skill package: {name}")
        oid = blob.decode("ascii")
        size = git(source, "cat-file", "-s", oid)
        if not size.isdecimal() or int(size) > _FILE_LIMITS[filename]:
            raise ValueError(f"Unavailable or oversized file in skill package: {name}")
        data = git_output(source, "cat-file", "blob", oid)
        if data is None or len(data) != int(size):
            raise ValueError(f"Could not read committed skill package: {name}")
        files[filename] = data
    if _SKILL_FILE not in files:
        raise ValueError(f"Missing SKILL.md for {name}")
    return files


def build_plan(
    source: Path, revision: str, project: Path, names: list[str]
) -> InstallationPlan:
    """Read committed package bytes and preview creation at unoccupied destinations."""
    if not _REVISION.fullmatch(revision):
        raise ValueError("Use a full approved Git commit SHA")
    source = source.resolve(strict=True)
    if (
        project_root(source) != source
        or git(source, "rev-parse", "--verify", f"{revision}^{{commit}}") != revision
    ):
        raise ValueError("Select a catalog checkout containing the approved commit")
    project = project_root(project)
    selected = sorted({slug(name) for name in names})
    if not selected:
        raise ValueError("Select at least one skill")
    if {"synced", "anthropic-skills"}.intersection(selected):
        raise ValueError("Reserved Claude Code skill name")

    toolkit_tree = f"{revision}:core/skills"
    tree = (
        toolkit_tree
        if git(source, "cat-file", "-t", toolkit_tree) == "tree"
        else f"{revision}:skills"
    )
    root = checked(project, SKILL_ROOT)
    for parent in (root.parent, root):
        if parent.exists() and not parent.is_dir():
            raise ValueError("Expected a Claude Code skills directory")
    occupied = (
        {entry.name.casefold() for entry in root.iterdir()} if root.is_dir() else set()
    )
    files = []
    for name in selected:
        directory = SKILL_ROOT / name
        checked(project, directory)
        if name in occupied:
            raise ValueError(f"Skill destination already exists: {name}")
        package = _package(source, tree, name)
        skill = _render_skill(package[_SKILL_FILE], name)
        files.append(PlannedFile(directory / "SKILL.md", skill))
        if _PARAMETER_FILE in package:
            parameters = package[_PARAMETER_FILE]
            _validate_parameters(parameters, name)
            files.append(PlannedFile(directory / "parameters.json", parameters))
    return InstallationPlan(source, revision, project, tuple(files))
