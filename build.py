from pathlib import Path
from shutil import copytree, ignore_patterns


ROOT = Path(__file__).resolve().parent


def main():
    copytree(
        ROOT / "static",
        ROOT / "public" / "static",
        dirs_exist_ok=True,
        ignore=ignore_patterns(
            "uploads", "processed", "__pycache__", "*.pyc", "*.pyo"
        ),
    )


if __name__ == "__main__":
    main()
