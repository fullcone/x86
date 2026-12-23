"""Preserve the existing ImmortalWrt TUIC image policy across upstream syncs."""
import argparse
import re
from pathlib import Path

TUIC_TARGETS = frozenset((
    "R2S", "R3S", "R4S", "R4SE", "R5C", "R5S", "R66S", "R68S", "R6C", "R6S",
    "X86", "X86_AllImages", "X86_VMware",
))
TUIC_CONFIG = "CONFIG_PACKAGE_tuic-client=y"
TUIC_PACKAGE = "tuic-client - 2.0.0-r1"
TUIC_OPTION = re.compile(r"^(?:CONFIG_PACKAGE_tuic-client=.*|# CONFIG_PACKAGE_tuic-client is not set)$", re.M)


def restore_configs(directory):
    paths = [directory / f"{target}.config" for target in sorted(TUIC_TARGETS)]
    contents = [(path, path.read_text(encoding="utf-8")) for path in paths]
    for path, original in contents:
        # Replace the first occurrence in place to avoid unrelated config churn.
        matches = list(TUIC_OPTION.finditer(original))
        if len(matches) == 1:
            selected = TUIC_OPTION.sub(TUIC_CONFIG, original)
        else:
            selected = re.sub(r"(?m)^(?:CONFIG_PACKAGE_tuic-client=.*|# CONFIG_PACKAGE_tuic-client is not set)\n?", "", original)
            selected = selected.rstrip("\n") + "\n" + TUIC_CONFIG + "\n"
        if selected != original:
            path.write_text(selected, encoding="utf-8")


def require_config(source, target, config):
    if source == "immortalwrt" and target in TUIC_TARGETS:
        if [entry.group() for entry in TUIC_OPTION.finditer(config)] != [TUIC_CONFIG]:
            raise SystemExit(f"{target}: defconfig must keep {TUIC_CONFIG}")


def require_manifest(source, target, path, lines):
    if source == "immortalwrt" and target in TUIC_TARGETS:
        entries = [line for line in lines if line.startswith("tuic-client - ")]
        if entries != [TUIC_PACKAGE]:
            raise SystemExit(f"{target}: {path} must contain {TUIC_PACKAGE}; found {entries}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    restore = commands.add_parser("restore")
    restore.add_argument("directory", type=Path)
    check = commands.add_parser("check")
    check.add_argument("source")
    check.add_argument("target")
    check.add_argument("config", type=Path)
    args = parser.parse_args()
    if args.command == "restore":
        restore_configs(args.directory)
    else:
        require_config(args.source, args.target, args.config.read_text(encoding="utf-8"))
