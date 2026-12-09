import os
import re
import sys
import unicodedata
from pathlib import Path

START_MARKER = "<!-- TOC:START -->"
END_MARKER = "<!-- TOC:END -->"
EXCLUDED_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "_site"}


def slugify_github(text: str) -> str:
    """Approche une ancre GitHub à partir d'un texte de titre."""
    normalized = unicodedata.normalize("NFKD", text)
    without_accents = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    lowered = without_accents.lower().strip()
    cleaned = re.sub(r"[^\w\s-]", "", lowered)
    slug = re.sub(r"[\s_]+", "-", cleaned).strip("-")
    return slug


def extract_headings(md_path: Path) -> list[tuple[int, str]]:
    """Extrait les titres Markdown (niveau, texte) en ignorant les blocs de code."""
    headings: list[tuple[int, str]] = []
    in_code_block = False

    content = md_path.read_text(encoding="utf-8")
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue

        match = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)
        if match:
            level = len(match.group(1))
            title = re.sub(r"[*_`~]", "", match.group(2)).strip()
            if title:
                headings.append((level, title))

    return headings


def find_markdown_files(root: Path) -> list[Path]:
    """Liste tous les fichiers .md du dépôt triés par chemin relatif."""
    md_files: list[Path] = []
    for current_root, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS and not d.startswith(".github"))
        for filename in sorted(files):
            if filename.lower().endswith(".md"):
                md_files.append(Path(current_root) / filename)
    return md_files


def build_recursive_toc(root: Path, readme_path: Path) -> str:
    """Construit la table des matières récursive pour l'ensemble des fichiers .md."""
    md_files = find_markdown_files(root)
    lines: list[str] = [
        START_MARKER,
        "## Table des matières globale",
        "",
    ]

    for md_file in md_files:
        rel_path = md_file.relative_to(root).as_posix()
        file_label = "README.md (racine)" if md_file.resolve() == readme_path.resolve() else rel_path
        lines.append(f"- [{file_label}]({rel_path})")

        headings = extract_headings(md_file)
        if not headings:
            continue

        base_level = headings[0][0]
        anchor_counts: dict[str, int] = {}

        for level, title in headings:
            slug = slugify_github(title)
            if not slug:
                continue

            count = anchor_counts.get(slug, 0)
            anchor = slug if count == 0 else f"{slug}-{count}"
            anchor_counts[slug] = count + 1

            relative_depth = max(0, level - base_level)
            indent = "  " * (relative_depth + 1)
            lines.append(f"{indent}- [{title}]({rel_path}#{anchor})")

    lines.append(END_MARKER)
    return "\n".join(lines) + "\n"


def append_toc_to_readme(root: Path, readme_relative: str = "README.md") -> None:
    """Ajoute ou met à jour la table des matières à la fin du README."""
    readme_path = (root / readme_relative).resolve()
    if not readme_path.exists():
        readme_path.write_text("# Projet\n", encoding="utf-8")

    toc_block = build_recursive_toc(root, readme_path)
    current_content = readme_path.read_text(encoding="utf-8")

    pattern = re.compile(
        rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}\n?",
        re.DOTALL,
    )

    if pattern.search(current_content):
        updated_content = pattern.sub(toc_block, current_content).rstrip() + "\n"
    else:
        separator = "\n\n" if not current_content.endswith("\n\n") else ""
        if current_content and not current_content.endswith("\n"):
            separator = "\n\n"
        elif current_content.endswith("\n") and not current_content.endswith("\n\n"):
            separator = "\n"
        updated_content = current_content + separator + toc_block

    readme_path.write_text(updated_content, encoding="utf-8")


if __name__ == "__main__":
    target_dir = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd().resolve()
    append_toc_to_readme(target_dir)
    print("Table des matières mise à jour dans README.md.")