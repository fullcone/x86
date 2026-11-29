#!/usr/bin/env python3
"""Pin TUIC to 2.0.0 until the helloworld feed migrates the recipe."""
import hashlib
import re
import subprocess
import tempfile
import sys
from pathlib import Path

RECIPE = Path("feeds/helloworld/tuic-client/Makefile")
REVISIONS = {
    "PKG_VERSION": ("1.7.2", "2.0.0"),
    "PKG_SOURCE_URL": (
        "https://codeload.github.com/Itsusinn/tuic/tar.gz/v$(PKG_VERSION)?",
        "https://codeload.github.com/Itsusinn/tuic/tar.gz/a653e322908bbff9f3ebf70faff17cb4b610a24c?",
    ),
    "PKG_HASH": (
        "7a08641826cb7e166ae6db06f367ffeeeddd17f11ee5ae23435ec5701099149a",
        "bc40d9d264fe11219cdcb57c60ce74efe883fdd033f12dbbf13fbeb0804c3284",
    ),
    "PKG_LICENSE": ("GPL-3.0-only", "GPL-3.0-or-later"),
}


def patch_recipe(text: str) -> str:
    for key, (before, after) in REVISIONS.items():
        pattern = re.compile(rf"^{key}:=(.*)$", re.MULTILINE)
        found = pattern.findall(text)
        if found not in ([before], [after]):
            raise ValueError(f"unexpected {key}: {found!r}; review upstream TUIC recipe")
        text = pattern.sub(lambda _: f"{key}:={after}", text)
    build = re.compile(r"^([ \t]*cargo build --release)( --locked)?(?= \\$)", re.MULTILINE)
    text, count = build.subn(lambda match: match[1] + " --locked", text)
    if count != 1:
        raise ValueError("unexpected TUIC cargo command; review upstream recipe")
    dependency = re.compile(r"^(\s*DEPENDS:=@\([^\n)]+\))( \+libstdcpp)?$", re.MULTILINE)
    text, count = dependency.subn(lambda match: match[1] + " +libstdcpp", text)
    if count != 1:
        raise ValueError("unexpected TUIC architecture dependency")
    return text


def prefetch() -> None:
    url = REVISIONS["PKG_SOURCE_URL"][1]
    expected = REVISIONS["PKG_HASH"][1]
    filename = "tuic-client-2.0.0.tar.gz"
    destination = Path("dl") / filename
    destination.parent.mkdir(exist_ok=True)

    def verified(path: Path) -> bool:
        return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected

    if not verified(destination):
        with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
            temporary = Path(directory) / filename
            subprocess.run(
                ["curl", "--fail", "--silent", "--show-error", "--location",
                 "--connect-timeout", "10", "--max-time", "45",
                 "--retry", "2", "--retry-max-time", "100",
                 "--output", str(temporary), url + "/" + filename],
                check=True,
            )
            if not verified(temporary):
                raise ValueError(f"SHA-256 mismatch for {filename}")
            temporary.replace(destination)
    print(f"Verified {filename} SHA-256 {expected}")


def obsolete_patch(recipe: Path) -> Path | None:
    """Only remove the audited 1.x patch; report any unexpected replacement."""
    path = recipe.parent / "patches" / "001-Fix-rust-stable-build.patch"
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8").encode("utf-8")
    if hashlib.sha256(raw).hexdigest() != "9f25f63aa48e7f56370fa1854f674aec7777d376985f93567f2d434a0eff8fd0":
        raise ValueError(f"unexpected content in {path.name}; review upstream TUIC patch")
    return path


def main() -> None:
    recipe = Path(sys.argv[1]) if len(sys.argv) == 2 else RECIPE
    try:
        previous = recipe.read_text(encoding="utf-8")
        updated = patch_recipe(previous)
        retired_patch = obsolete_patch(recipe)
        if updated != previous:
            recipe.write_text(updated, encoding="utf-8", newline="\n")
        print("Pinned tuic-client 2.0.0 source and Cargo.lock")
        if len(sys.argv) == 1:
            prefetch()
        if retired_patch is not None:
            retired_patch.unlink()
            print(f"Removed obsolete TUIC 1.x patch {retired_patch.name}")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"TUIC package preparation: {exc}") from exc


if __name__ == "__main__":
    main()
