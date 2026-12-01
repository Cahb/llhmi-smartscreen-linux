"""smartscreen-init: copy the example config to $SMARTSCREEN_CONFIG (default ~/.config/smartscreen)."""
import os
import shutil
import sys

from . import pagekit as K


def main():
    dst = K.CONFIG_DIR
    if os.path.exists(os.path.join(dst, "pages.py")) and "--force" not in sys.argv:
        sys.exit(f"{dst}/pages.py exists; not overwriting (use --force)")
    shutil.copytree(K.EXAMPLE_DIR, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    print(f"example config copied to {dst}\n"
          f"next: edit {dst}/pages.py, then smartscreen-build && smartscreen-upload {dst}/build/img.dat --yes")


if __name__ == "__main__":
    main()
