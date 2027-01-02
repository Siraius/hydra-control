"""Generate GitHub release notes from a full checkout of the release history."""
import argparse
import html
import re
import subprocess

from release import REPO, version


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8").strip()


def plain(text):
    """Keep commit messages as text even when they contain Markdown or HTML."""
    return "".join("\\" + c if c in "\\`*_{}[]()#!|~" else c for c in html.escape(text, quote=False))


def notes(previous, tag, *, preview=False):
    if not previous.startswith("v") or not tag.startswith("v") or version(tag[1:]) <= version(previous[1:]):
        raise ValueError("Use a version newer than the previous release")
    end = "HEAD" if preview else f"refs/tags/{tag}"
    start = f"refs/tags/{previous}"
    if git("merge-base", start, end) != git("rev-parse", f"{start}^{{commit}}"):
        raise ValueError("The previous release must be an ancestor of this release")
    path = f"docs/releases/{tag[1:]}.md"
    if git("ls-tree", "--name-only", end, "--", path):
        summary = git("show", f"{end}:{path}")
    elif not preview and git("cat-file", "-t", end) == "tag":
        summary = git("for-each-ref", "--format=%(contents:subject)%0a%0a%(contents:body)", end)
    else:
        raise ValueError(f"Provide a release summary in {path} or an annotated tag")

    base = f"https://github.com/{REPO}"
    lines = [summary, "", f"## Commits since {previous}", ""]
    commits = git("rev-list", "--reverse", "--topo-order", f"{start}..{end}").splitlines()
    if not commits:
        raise ValueError("Nothing changed since the previous release")
    for sha in commits:
        subject, body = git("show", "-s", "--format=%s%x00%b", sha).split("\0", 1)
        lines.append(f"- [`{sha[:7]}`]({base}/commit/{sha}) **{plain(subject)}**")
        for paragraph in re.split(r"\n\s*\n", body.strip()):
            if paragraph:
                lines.extend(["", "  " + plain(" ".join(paragraph.splitlines()))])
        lines.append("")
    lines.append(f"[Compare {previous} with {tag}]({base}/compare/{previous}...{tag})")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("previous")
    parser.add_argument("tag")
    parser.add_argument("--preview", action="store_true", help="Use local HEAD before tagging")
    args = parser.parse_args()
    print(notes(args.previous, args.tag, preview=args.preview))
