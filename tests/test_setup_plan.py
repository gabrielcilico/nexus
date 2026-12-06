import os
import subprocess
from pathlib import Path

import pytest

from nexus.setup_plan import build_plan
from nexus.storage import digest

SKILL = b"---\nname: sample-task\ndescription: Synthetic planning skill\n---\n\nPlan a task.\n"
PARAMETERS = b'{"sample.preference":{"type":"string","required":false}}\n'


def git(root, *args):
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    ).stdout.strip()


def init(root):
    root.mkdir()
    git(root, "init")
    return root


def commit(root, *, executable=None):
    git(root, "add", ".")
    if executable is not None:
        git(root, "update-index", "--chmod=+x", executable)
    git(
        root,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "Synthetic package",
    )
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def trees(tmp_path):
    return init(tmp_path / "source checkout"), init(tmp_path / "consumer checkout")


def package(root, layout="core/skills", *, skill=SKILL, parameters=None):
    folder = root / layout / "sample-task"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_bytes(skill)
    if parameters is not None:
        (folder / "parameters.json").write_bytes(parameters)
    return folder


@pytest.mark.parametrize(
    "layout, parameters", [("core/skills", PARAMETERS), ("skills", None)]
)
def test_preview_uses_only_approved_commit(trees, layout, parameters):
    source, project = trees
    folder = package(source, layout, parameters=parameters)
    (source / ".gitattributes").write_text("* -text\n", encoding="utf-8")
    approved = commit(source)
    (folder / "SKILL.md").write_bytes(SKILL.replace(b"Plan a task", b"New revision"))
    commit(source)
    (folder / "parameters.json").write_bytes(b"uncommitted data")
    unrelated = project / ".claude" / "skills" / "unrelated"
    unrelated.mkdir(parents=True)
    (unrelated / "SKILL.md").write_bytes(b"unrelated fixture")
    project_status = git(project, "status", "--porcelain")
    source_status = git(source, "status", "--porcelain")

    plan = build_plan(source, approved, project, ["sample-task"])

    assert plan.revision == approved
    assert plan.project == project.resolve()
    expected = {
        "SKILL.md": SKILL.replace(
            b"\n---\n", b"\ndisable-model-invocation: true\n---\n"
        )
    }
    if parameters is not None:
        expected["parameters.json"] = parameters
    assert {file.destination.name: file.contents for file in plan.files} == expected
    for file in plan.files:
        assert file.destination.parent == Path(".claude/skills/sample-task")
        assert file.sha256 == digest(file.contents)
        assert not (project / file.destination).exists()
    assert git(project, "status", "--porcelain") == project_status
    assert git(source, "status", "--porcelain") == source_status


@pytest.mark.parametrize("revision", ["HEAD", "0" * 12, "0" * 40])
def test_revision_must_identify_a_local_commit(trees, revision):
    source, project = trees
    package(source)
    commit(source)
    with pytest.raises(ValueError, match="commit"):
        build_plan(source, revision, project, ["sample-task"])


def test_sha256_prefix_is_not_a_full_commit_id(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    git(source, "init", "--object-format=sha256")
    git(source, "config", "core.longpaths", "true")
    project = init(tmp_path / "consumer")
    package(source)
    approved = commit(source)
    with pytest.raises(ValueError, match="commit"):
        build_plan(source, approved[:40], project, ["sample-task"])
    assert build_plan(source, approved, project, ["sample-task"]).revision == approved


@pytest.mark.parametrize(
    "name", ["../sample-task", "con", "synced", "anthropic-skills"]
)
def test_rejects_unsafe_skill_identifiers(trees, name):
    source, project = trees
    package(source)
    with pytest.raises(ValueError):
        build_plan(source, commit(source), project, [name])


@pytest.mark.parametrize(
    "obstacle", [".claude", ".claude/skills", ".claude/skills/Sample-Task"]
)
def test_rejects_existing_destination_or_file_ancestor(trees, obstacle):
    source, project = trees
    package(source)
    target = project / obstacle
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"existing unmanaged content")
    with pytest.raises(ValueError, match="directory|already exists"):
        build_plan(source, commit(source), project, ["sample-task"])
    assert target.read_bytes() == b"existing unmanaged content"


@pytest.mark.parametrize(
    "content", [b"[]", b'{"mode":{},"mode":{}}', b'{"mode":NaN}', b"\xff"]
)
def test_rejects_invalid_parameter_declarations(trees, content):
    source, project = trees
    package(source, parameters=content)
    with pytest.raises(ValueError, match="parameter"):
        build_plan(source, commit(source), project, ["sample-task"])
    assert not (project / ".claude").exists()


@pytest.mark.parametrize(
    "content, field",
    [
        (b'{"mode":{"required":false}}', "type"),
        (b'{"mode":{"type":1,"required":false}}', "type"),
        (b'{"mode":{"type":"integer","required":false}}', "type"),
        (b'{"mode":{"type":"string"}}', "required"),
        (b'{"mode":{"type":"string","required":"false"}}', "required"),
        (b'{"mode":{"type":"string","required":0}}', "required"),
        (
            b'{"mode":{"type":"string","required":false,"allowedValues":"text"}}',
            "allowedValues",
        ),
        (
            b'{"mode":{"type":"string","required":false,"allowedValues":["text",1]}}',
            "allowedValues",
        ),
    ],
)
def test_rejects_semantically_invalid_parameter_declarations(trees, content, field):
    source, project = trees
    package(source, parameters=content)
    with pytest.raises(ValueError, match=rf"parameter.*{field}"):
        build_plan(source, commit(source), project, ["sample-task"])


@pytest.mark.parametrize(
    "issue", ["helper", "missing", "dynamic", "fenced", "permissions"]
)
def test_rejects_unsupported_package_content(trees, issue):
    source, project = trees
    skill = SKILL
    if issue == "dynamic":
        skill += b"!`example command`\n"
    if issue == "fenced":
        skill += b"```!\nexample command\n```\n"
    if issue == "permissions":
        skill = skill.replace(b"\n---\n", b"\nallowed-tools: Bash\n---\n")
    folder = package(source, skill=skill, parameters=PARAMETERS)
    if issue == "helper":
        (folder / "helper.sh").write_bytes(b"synthetic helper")
    if issue == "missing":
        (folder / "SKILL.md").unlink()
    with pytest.raises(ValueError, match="Unsupported|Missing|Dynamic|metadata"):
        build_plan(source, commit(source), project, ["sample-task"])
    assert not (project / ".claude").exists()


def test_rejects_committed_executable_skill(trees):
    source, project = trees
    git(source, "config", "core.filemode", "true")
    folder = package(source, parameters=PARAMETERS)
    skill = (folder / "SKILL.md").relative_to(source).as_posix()
    revision = commit(source, executable=skill)

    entry = git(source, "ls-tree", revision, "--", skill)
    assert entry.split()[:2] == ["100755", "blob"], entry
    with pytest.raises(ValueError, match="Unsupported file"):
        build_plan(source, revision, project, ["sample-task"])
    assert not (project / ".claude").exists()
