import pytest

from release_notes import git, notes


def test_notes_use_only_commits_in_release(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    git("config", "user.name", "Tester")
    git("config", "user.email", "test@example.org")
    git("commit", "--allow-empty", "-m", "Previous work")
    git("tag", "v0.8.0")
    git("commit", "--allow-empty", "-m", "Show battery", "-m", "Use existing readings.")
    first = git("rev-parse", "HEAD")
    folder = tmp_path / "docs/releases"
    folder.mkdir(parents=True)
    (folder / "0.9.0.md").write_text("## Highlights\n\nSee your charge at a glance.")
    git("add", "docs")
    git("commit", "-m", "Explain [battery] colors")
    second = git("rev-parse", "HEAD")
    preview = notes("v0.8.0", "v0.9.0", preview=True)
    git("tag", "-a", "v0.9.0", "-m", "Tag summary")
    git("commit", "--allow-empty", "-m", "Unreleased work")
    result = notes("v0.8.0", "v0.9.0")
    assert preview == result
    assert "## Highlights" in result and "Tag summary" not in result
    assert "Previous work" not in result and "Unreleased work" not in result
    assert result.index(f"/commit/{first}") < result.index(f"/commit/{second}")
    assert "Use existing readings." in result and r"Explain \[battery\] colors" in result
    assert "/compare/v0.8.0...v0.9.0" in result
    git("tag", "-a", "v0.10.0", "-m", "New feature", "-m", "Upgrade details.")
    assert "Upgrade details." in notes("v0.9.0", "v0.10.0")
    with pytest.raises(ValueError):
        notes("v0.9.0", "v0.8.0")
