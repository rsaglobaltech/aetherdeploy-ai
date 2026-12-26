"""Which branch or tag may go to each environment.

``main`` is production. Work and non-urgent fixes gather in ``release/X.Y.Z``;
an urgent fix goes to ``main`` through ``hotfix/X.Y.Z``; a tag ``vX.Y.Z`` on
``main`` publishes.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

_NUMBER = r"(?:0|[1-9]\d*)"
_VERSION = rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}"
MAIN_BRANCHES = ("main", "master")

WORKING_BRANCH = r"(?:feature|bugfix)/.+"

# environment → (what its branch looks like, how to say it)
_BRANCHES: dict[str, tuple[str, str]] = {
    "feature": (WORKING_BRANCH, "a branch feature/xxx or bugfix/xxx"),
    "integration": (rf"release/{_VERSION}", "a branch release/X.Y.Z"),
    "release": (rf"release/{_VERSION}", "a branch release/X.Y.Z"),
    "hotfix": (rf"hotfix/{_VERSION}", "a branch hotfix/X.Y.Z"),
}


class GitError(RuntimeError):
    """Git could not answer."""


def git(path: Path, *args: str) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=path, capture_output=True, text=True, encoding="utf-8", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError(str(exc)) from exc
    if done.returncode != 0:
        raise GitError(done.stderr.strip() or f"git {args[0]} failed")
    return done.stdout.strip()


def current_branch(path: Path) -> str | None:
    """The branch checked out in ``path``; None on a detached commit, such as a tag."""
    return git(path, "branch", "--show-current") or None


def version_of(name: str) -> str | None:
    """``1.4.0`` for ``release/1.4.0``, ``hotfix/1.4.0`` and ``v1.4.0``."""
    match = re.fullmatch(rf"(?:(?:release|hotfix)/|v)({_VERSION})", name)
    return match.group(1) if match else None


def version_tag(path: Path) -> str | None:
    """The tag vX.Y.Z of the commit checked out in ``path``, the newest if it has several."""
    versions = [version for tag in git(path, "tag", "--points-at", "HEAD").splitlines()
                if tag.startswith("v") and (version := version_of(tag))]
    newest = max(versions, key=lambda version: [int(n) for n in version.split(".")], default=None)
    return f"v{newest}" if newest else None


def why_not_from_here(path: Path, env: str) -> str | None:
    """The reason ``env`` cannot receive what is checked out in ``path``, for the person."""
    if env == "local":
        return None
    try:
        git(path, "rev-parse", "HEAD")
        branch = current_branch(path)
        if env == "prod":
            # A new branch shares its commit with the tag it starts from: the name decides.
            if branch and version_of(branch):  # promoting it: its own tag, wherever main put it
                published = git(path, "tag", "--list", f"v{version_of(branch)}")
            else:
                published = (branch is None or branch in MAIN_BRANCHES) and version_tag(path)
            if published:
                return None
            if branch and version_of(branch):
                tag = f"v{version_of(branch)}"
                return (f"prod only accepts a tag vX.Y.Z of main, and {tag} does not exist yet: "
                        f"merge {branch} into main, create the tag {tag} there and try again.")
            return f"prod only accepts a tag vX.Y.Z of main, and this is {_named(branch)}."
    except GitError as exc:
        return f"'{env}' needs a Git repository with commits, to know which version it deploys. Git says: {exc}"
    pattern, expected = _BRANCHES[env]
    if branch and re.fullmatch(pattern, branch):
        return None
    return f"{env} only accepts {expected}, and this is {_named(branch)}."


def _named(branch: str | None) -> str:
    return f"the branch {branch}" if branch else "a commit without a branch"


def why_not_merge(head: str, base: str) -> str | None:
    """The reason a pull request from ``head`` cannot go to ``base``, for the person."""
    releases = _BRANCHES["release"][0]
    if re.fullmatch(WORKING_BRANCH, head):
        if re.fullmatch(releases, base):
            return None
        return f"{head} must go to a release, a branch release/X.Y.Z, not to {base}. Only a release or a hotfix goes to main."
    if base in MAIN_BRANCHES and version_of(head) and "/" in head:
        return None
    if head in MAIN_BRANCHES and re.fullmatch(releases, base):
        return None  # brings a published fix to an open release
    return (f"{head} cannot go to {base}. feature/xxx and bugfix/xxx go to release/X.Y.Z; "
            "release/X.Y.Z and hotfix/X.Y.Z go to main.")


# ---------------------------------------------------------------------------
# What a version contains
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Version:
    """The code checked out in a folder, as an environment is going to receive it."""

    number: str
    commit: str
    tree: str                     # identifies the code: two commits may have the same
    built: dict | None = None     # prod: the record of what was validated

    def record(self, env: str, **built: str) -> dict:
        return {"version": self.number, "commit": self.commit, "tree": self.tree, "environment": env, **built}


def why_not_this_version(path: Path, env: str, releases) -> tuple[Version | None, str | None]:
    """The version ``env`` is going to receive, or why it cannot, for the person."""
    if env not in ("release", "hotfix", "prod"):
        return None, None
    try:
        changed = git(path, "status", "--porcelain", "--", ".", ":(exclude).aetherdeploy")
        if changed:
            return None, f"'{env}' only accepts committed code, and there are changes without a commit:\n{changed}"
        if env == "prod":
            return _to_publish(path, releases)
        number = version_of(current_branch(path) or "") or ""
        problem = _incomplete_release(path, number) if env == "release" else _not_from_prod(path, number, releases)
        return (None, problem) if problem else (Version(number, git(path, "rev-parse", "HEAD"), _tree(path, "HEAD")), None)
    except GitError as exc:
        return None, f"Git could not tell which version '{env}' would receive: {exc}"


def _to_publish(path: Path, releases) -> tuple[Version | None, str | None]:
    branch = version_of(current_branch(path) or "")
    tag = f"v{branch}" if branch else version_tag(path) or ""  # a branch: promoting what was just validated
    commit, tree, number = git(path, "rev-parse", f"{tag}^{{commit}}"), _tree(path, tag), tag[1:]
    if tree != _tree(path, "HEAD"):
        return None, f"The code here is not the code of {tag}. Check out {tag} and try again."
    if not _is_in(path, commit, _main(path)):
        return None, f"{tag} is not in main. Only what is merged into main is published."

    before = releases.published(number)
    if before and before["commit"] != commit:
        return None, f"{tag} was already published from another commit. A published version does not change: create a new one."
    built = before or releases.validated_code(tree)  # before: going back to a version already published
    if built is None:
        return None, _never_validated(path, tag, releases.validated(number))
    if built["version"] != number:
        return None, f"This code was validated as v{built['version']}, not as {tag}. Create the tag v{built['version']}."
    prod = releases.in_prod()
    if prod and not before and not _is_in(path, prod["commit"], commit):
        return None, f"{tag} does not contain v{prod['version']}, which is in prod: publishing it would lose that fix."
    return Version(number, commit, tree, built), None


def _never_validated(path: Path, tag: str, last: dict | None) -> str:
    if last is None:
        return f"{tag} was never validated: deploy release/{tag[1:]} to release, or hotfix/{tag[1:]} to hotfix, first."
    try:
        differ = ", ".join(git(path, "diff", "--name-only", last["commit"], tag).splitlines())
    except GitError:
        differ = "Git does not have the validated commit here"
    branch = f"{last['environment']}/{tag[1:]}"
    return (f"{tag} is not the code that was validated in {last['environment']}. Different files: {differ}. "
            f"Bring main into {branch}, validate {branch} again and publish that.")


def _incomplete_release(path: Path, number: str) -> str | None:
    main = _main(path)
    if _is_in(path, main, "HEAD"):
        return None
    missing = [tag for tag in git(path, "tag", "--merged", main, "--no-merged", "HEAD").splitlines() if version_of(tag)]
    what = ", ".join(missing) or "commits that are already in main"
    return f"release/{number} lacks {what}: it would be lost. Merge main into release/{number} and try again."


def _not_from_prod(path: Path, number: str, releases) -> str | None:
    prod = releases.in_prod()
    if prod is None:
        return "There is nothing in prod yet, so there is nothing to fix urgently. Publish a release first."
    start = f"v{prod['version']}"
    must = f"hotfix/{number} must start from {start}, which is in prod"
    if not _is_in(path, prod["commit"], "HEAD"):
        return f"{must}, and it does not contain it."
    main = _main(path)
    for other in open_releases(path):  # what they share with it and is not in main was never published
        if not _is_in(path, git(path, "merge-base", "HEAD", other), main):
            return f"{must}. It brings unpublished changes from {other}."
    return None


def open_releases(path: Path) -> list[str]:
    """Branches release/X.Y.Z that main does not contain yet, here and in the remote."""
    main, found = _main(path), {}
    for ref in git(path, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/release", "refs/heads/release").splitlines():
        name = ref.removeprefix("origin/")
        if version_of(name) and not _is_in(path, ref, main):
            found.setdefault(name, ref)
    return list(found.values())


def without(path: Path, commit: str) -> list[str]:
    """Open releases that do not contain ``commit`` yet."""
    return [ref.removeprefix("origin/") for ref in open_releases(path) if not _is_in(path, commit, ref)]


def _main(path: Path) -> str:
    """The main branch, as the remote has it when there is one."""
    for name in (*(f"origin/{b}" for b in MAIN_BRANCHES), *MAIN_BRANCHES):
        if git(path, "for-each-ref", "--format=%(refname:short)", f"refs/remotes/{name}", f"refs/heads/{name}"):
            return name
    raise GitError("there is no branch main or master")


def _tree(path: Path, ref: str) -> str:
    return git(path, "rev-parse", f"{ref}^{{tree}}")


def _is_in(path: Path, commit: str, ref: str) -> bool:
    return git(path, "merge-base", commit, ref) == git(path, "rev-parse", f"{commit}^{{commit}}")
