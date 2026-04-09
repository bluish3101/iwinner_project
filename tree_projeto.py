# tree_projeto.py
import os

IGNORAR = {
    ".nicegui", "__pycache__", ".git",
    ".mypy_cache", ".pytest_cache", "node_modules",
    "site-packages", ".venv"
}

def tree(path, prefix=""):
    try:
        entries = sorted(
            [e for e in os.scandir(path) if e.name not in IGNORAR],
            key=lambda e: (not e.is_dir(), e.name.lower())
        )
    except PermissionError:
        return

    for i, entry in enumerate(entries):
        connector = "\\-- " if i == len(entries) - 1 else "+-- "
        print(prefix + connector + entry.name)
        if entry.is_dir():
            extension = "    " if i == len(entries) - 1 else "|   "
            tree(entry.path, prefix + extension)

print("projeto_winner/")
tree(".")
