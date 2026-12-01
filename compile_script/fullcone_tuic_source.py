#!/usr/bin/env python3
"""Pin TUIC to 2.0.0 until the helloworld feed migrates the recipe."""
import hashlib
import os
import re
import subprocess
import shlex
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



ARM64_MUSL = "aarch64-unknown-linux-musl"


def cargo_with_bindgen(args: list[str]) -> None:
    """Set target-only Clang flags outside of OpenWrt's Make expansion."""
    target, toolchain, *command = args
    divider = command.index("--")
    compiler, cargo = command[:divider], command[divider + 1:]
    env = os.environ.copy()
    if target == ARM64_MUSL:
        probe = subprocess.run(
            [*compiler, "-M", "-x", "c", "-"],
            input="#include <stdlib.h>\n", text=True, stdout=subprocess.PIPE, check=True,
        )
        dependencies = shlex.split(probe.stdout.replace("\\\n", " ").partition(":")[2])
        # GCC may enter a fortify wrapper before the real musl header via
        # #include_next. Preserve the whole chain in preprocessing order.
        headers = list(dict.fromkeys(Path(x).absolute() for x in dependencies
                                     if Path(x).name == "stdlib.h"))
        root = Path(toolchain).resolve(strict=True)
        if not headers or any(not path.resolve(strict=True).is_relative_to(root)
                              for path in headers):
            raise ValueError(f"unexpected ARM64 musl stdlib.h chain: {headers!r}")
        if f"BINDGEN_EXTRA_CLANG_ARGS_{target}" in env:
            raise ValueError("conflicting bindgen target flags")
        directories = list(dict.fromkeys(path.parent for path in headers))
        flags = ["-nostdlibinc", *(arg for path in directories for arg in ("-isystem", str(path)))]
        env["BINDGEN_EXTRA_CLANG_ARGS_aarch64_unknown_linux_musl"] = shlex.join(flags)
        print(f"TUIC bindgen ARM64 musl headers: {', '.join(map(str, directories))}", flush=True)
        if env.get("FC_TUIC_BINDGEN_TRACE") == "1":
            trace = subprocess.run(
                ["clang", f"--target={target}", *flags, "-H", "-fsyntax-only", "-x", "c", "-"],
                input="#include <stdlib.h>\n#include <stdint.h>\n", text=True,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            print(trace.stdout, end="", flush=True)
            traced = set(re.findall(r"(?m)^\.+ (.+)$", trace.stdout))
            if trace.returncode or any(str(path) not in traced for path in headers) or re.search(
                r"(?m)^\.+ /usr/(?:local/)?include/", trace.stdout
            ):
                raise ValueError("ARM64 Clang header validation failed")
    os.execvpe(cargo[0], cargo, env)


def patch_recipe(text: str) -> str:
    for key, (before, after) in REVISIONS.items():
        pattern = re.compile(rf"^{key}:=(.*)$", re.MULTILINE)
        found = pattern.findall(text)
        if found not in ([before], [after]):
            raise ValueError(f"unexpected {key}: {found!r}; review upstream TUIC recipe")
        text = pattern.sub(lambda _: f"{key}:={after}", text)
    helper = Path(__file__).resolve().as_posix()
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", helper):
        raise ValueError("unsupported TUIC helper path for OpenWrt Make")
    wrapper = (
        f'python3 {helper} --bindgen-exec "$(RUSTC_TARGET_ARCH)" "$(TOOLCHAIN_DIR)" '
        "$(TARGET_CC) $(TARGET_CPPFLAGS) -- "
    )
    cargo = "cargo build --release"
    build = re.compile(
        rf"^([ \t]*)(?:{re.escape(wrapper)})?{re.escape(cargo)}(?: --locked)?(?= \\$)",
        re.MULTILINE,
    )
    text, count = build.subn(lambda match: match[1] + wrapper + cargo + " --locked", text)
    if count != 1:
        raise ValueError("unexpected TUIC cargo command; review upstream recipe")
    continuation = " \\" + "\n"
    old_finish = "\t\t\t$(call Select/Features) ;" + continuation + "\t\tpopd"
    new_finish = "\t\t\t$(call Select/Features) &&" + continuation + "\t\tpopd"
    if text.count(old_finish) == 1 and new_finish not in text:
        text = text.replace(old_finish, new_finish, 1)
    elif text.count(new_finish) != 1 or old_finish in text:
        raise ValueError("unexpected TUIC cargo status handling")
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
        if sys.argv[1:2] == ["--bindgen-exec"]:
            cargo_with_bindgen(sys.argv[2:])
            return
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
