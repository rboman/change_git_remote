#!/usr/bin/env python3
"""
Parcourt recursivement un dossier et remplace les URLs de remotes Git :

    git@gitlab.uliege.be:...

par :

    git@ssh.gitlab.uliege.be:...

Le script ne lance aucune commande git : il lit et reecrit uniquement les fichiers
de configuration locaux. Cela evite toute connexion reseau ou tentative SSH.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


OLD_PREFIX = "git@gitlab.uliege.be:"
NEW_PREFIX = "git@ssh.gitlab.uliege.be:"


@dataclass
class Change:
    repo_dir: Path
    config_file: Path
    section: str
    key: str
    old_url: str
    new_url: str


@dataclass
class Summary:
    repos_found: int = 0
    configs_changed: int = 0
    urls_changed: int = 0
    configs_without_change: int = 0
    configs_unreadable: int = 0


def split_line_ending(line: str) -> tuple[str, str]:
    """Separe le contenu de fin de ligne pour preserver CRLF/LF."""
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n"):
        return line[:-1], "\n"
    return line, ""


def resolve_git_config(repo_dir: Path) -> Path | None:
    """
    Retourne le fichier config associe au depot.

    Dans un depot classique, .git est un dossier. Dans un worktree ou certains
    submodules, .git est un petit fichier qui pointe vers le vrai gitdir.
    """
    git_entry = repo_dir / ".git"

    if git_entry.is_dir():
        return git_entry / "config"

    if git_entry.is_file():
        try:
            first_line = git_entry.read_text(encoding="utf-8").splitlines()[0]
        except (OSError, UnicodeDecodeError, IndexError):
            return None

        marker = "gitdir:"
        if not first_line.lower().startswith(marker):
            return None

        raw_gitdir = first_line[len(marker) :].strip()
        gitdir = Path(raw_gitdir)
        if not gitdir.is_absolute():
            gitdir = repo_dir / gitdir
        return gitdir.resolve() / "config"

    return None


def iter_git_repositories(root: Path):
    """Trouve les dossiers qui ressemblent a des worktrees Git."""
    for dirpath, dirnames, filenames in os.walk(root):
        current_dir = Path(dirpath)

        if ".git" in dirnames or ".git" in filenames:
            config_file = resolve_git_config(current_dir)
            if config_file is not None:
                yield current_dir, config_file

            # Ne pas descendre dans les metadonnees internes de Git.
            if ".git" in dirnames:
                dirnames.remove(".git")


def rewrite_config(repo_dir: Path, config_file: Path) -> tuple[list[str], list[Change]]:
    """
    Prepare le nouveau contenu d'un .git/config et retourne les changements.

    Le parsing est volontairement leger et conservateur : on ne touche qu'aux
    cles "url" et "pushurl" dans les sections [remote "..."].
    """
    raw = config_file.read_bytes()
    text = raw.decode("utf-8", errors="surrogateescape")

    lines = text.splitlines(keepends=True)
    new_lines: list[str] = []
    changes: list[Change] = []
    current_section = ""
    in_remote_section = False

    section_re = re.compile(r"^\s*\[([^\]]+)\]\s*(?:[#;].*)?$")
    url_re = re.compile(
        r"^(\s*(url|pushurl)\s*=\s*)([\"']?)(.*?)(\3)(\s*)$",
        flags=re.IGNORECASE,
    )

    for line in lines:
        body, ending = split_line_ending(line)

        section_match = section_re.match(body)
        if section_match:
            current_section = section_match.group(1).strip()
            section_name = current_section.lower()
            in_remote_section = (
                section_name.startswith("remote ")
                or section_name.startswith("remote.")
            )
            new_lines.append(line)
            continue

        if in_remote_section:
            url_match = url_re.match(body)
            if url_match:
                prefix, key, quote, value, _, trailing_spaces = url_match.groups()
                if value.startswith(OLD_PREFIX):
                    new_value = NEW_PREFIX + value[len(OLD_PREFIX) :]
                    body = f"{prefix}{quote}{new_value}{quote}{trailing_spaces}"
                    changes.append(
                        Change(
                            repo_dir=repo_dir,
                            config_file=config_file,
                            section=current_section,
                            key=key,
                            old_url=value,
                            new_url=new_value,
                        )
                    )

        new_lines.append(body + ending)

    return new_lines, changes


def print_change(change: Change, dry_run: bool) -> None:
    action = "DRY-RUN" if dry_run else "MODIFIE"
    print(f"{action}: {change.repo_dir}")
    print(f"  config : {change.config_file}")
    print(f"  [{change.section}] {change.key}")
    print(f"    {change.old_url}")
    print(f" -> {change.new_url}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Remplace recursivement les remotes git@gitlab.uliege.be:... "
            "par git@ssh.gitlab.uliege.be:..."
        )
    )
    parser.add_argument(
        "root",
        nargs="?",
        default=".",
        help="Repertoire a parcourir recursivement (defaut : repertoire courant).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Affiche ce qui serait modifie sans ecrire de fichier.",
    )
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    summary = Summary()
    seen_configs: set[Path] = set()

    if not root.exists() or not root.is_dir():
        print(f"Erreur : le repertoire n'existe pas : {root}", file=sys.stderr)
        return 2

    print(f"Parcours de : {root}")
    print("Aucune commande git n'est executee ; seuls les fichiers config locaux sont lus.")
    if args.dry_run:
        print("Mode dry-run : aucune modification ne sera ecrite.")

    for repo_dir, config_file in iter_git_repositories(root):
        config_file = config_file.resolve()
        if config_file in seen_configs:
            continue
        seen_configs.add(config_file)

        summary.repos_found += 1

        try:
            new_lines, changes = rewrite_config(repo_dir, config_file)
        except OSError as exc:
            summary.configs_unreadable += 1
            print(f"INACCESSIBLE: {config_file} ({exc})", file=sys.stderr)
            continue

        if not changes:
            summary.configs_without_change += 1
            continue

        for change in changes:
            print_change(change, args.dry_run)

        summary.configs_changed += 1
        summary.urls_changed += len(changes)

        if not args.dry_run:
            new_text = "".join(new_lines)
            config_file.write_bytes(new_text.encode("utf-8", errors="surrogateescape"))

    print()
    print("Resume")
    print(f"  Depots trouves                 : {summary.repos_found}")
    print(f"  Fichiers config modifies       : {summary.configs_changed}")
    print(f"  URLs modifiees                 : {summary.urls_changed}")
    print(f"  Fichiers config sans changement: {summary.configs_without_change}")
    print(f"  Fichiers config inaccessibles  : {summary.configs_unreadable}")

    if args.dry_run:
        print("Dry-run termine : aucun fichier n'a ete modifie.")
    else:
        print("Termine.")

    return 1 if summary.configs_unreadable else 0


if __name__ == "__main__":
    raise SystemExit(main())
