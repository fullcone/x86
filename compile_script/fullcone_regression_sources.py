from pathlib import Path
import re
import subprocess
import sys

BANDIX_GOOD = "e9173f102306a447764b65a2a621bccd524c8c00"
BANDIX_REPO = Path("package/custom_packages/openwrt-bandix")
KERNEL_VERSION = Path("target/linux/generic/kernel-6.12")
ROCKCHIP_PATCH = Path("target/linux/rockchip/patches-6.12/700-phy-rockchip-snps-pcie3-rk3568-update-fw-when-init.patch")
OLD = " \t\t\t\t       reg, SRAM_INIT_DONE(reg),\n \t\t\t\t       0, 500);\n"
NEW = OLD.replace("0, 500", "1000, RK_PCIE_SRAM_INIT_TIMEOUT_US")


def bandix_version(repo):
    text = (repo / "openwrt-bandix/Makefile").read_text(encoding="utf-8")
    names = ("PKG_VERSION", "RUST_BANDIX_VERSION")
    found = [re.findall(rf"^{name}:=[ \t]*(\S+)[ \t]*$", text, re.M) for name in names]
    if any(len(field) != 1 for field in found):
        raise ValueError("Bandix Makefile no longer has unique version fields; review upstream")
    return tuple(field[0] for field in found)


def fix_bandix(root):
    repo = root / BANDIX_REPO
    version, binary_version = bandix_version(repo)
    if "null" in (version, binary_version):
        print(f"Bandix has an invalid version ({version}/{binary_version}); using verified upstream revision {BANDIX_GOOD}", flush=True)
        commit = subprocess.run(["git", "cat-file", "-e", BANDIX_GOOD + "^{commit}"], cwd=repo, stderr=subprocess.DEVNULL)
        if commit.returncode:
            subprocess.run(["git", "fetch", "--no-tags", "origin", BANDIX_GOOD], cwd=repo, check=True)
        subprocess.run(["git", "checkout", "--detach", BANDIX_GOOD], cwd=repo, check=True)
        version, binary_version = bandix_version(repo)
    if version != binary_version or not re.fullmatch(r"\d+(?:\.\d+)+", version):
        raise ValueError(f"Bandix package and binary versions are invalid or disagree: {version}/{binary_version}")
    print("Bandix source version:", version)


def fix_rockchip(root):
    patch = root / ROCKCHIP_PATCH
    if not patch.is_file():
        return
    contents = patch.read_text(encoding="utf-8")
    if OLD not in contents:
        return  # Upstream may already have refreshed or removed the old context.
    kernel = (root / KERNEL_VERSION).read_text(encoding="utf-8")
    match = re.search(r"^LINUX_VERSION-6\.12\s*=\s*\.(\d+)\s*$", kernel, re.M)
    if not match or contents.count(OLD) != 1:
        raise ValueError("Unexpected Rockchip PCIe patch or linux 6.12 version layout")
    if int(match.group(1)) < 121:
        return
    # 6.12.121 backports the SRAM polling timeout increase. Refresh the
    # context only: retain both the stable timeout and the existing PHY upload.
    patch.write_text(contents.replace(OLD, NEW), encoding="utf-8", newline="\n")
    print("Refreshed Rockchip PCIe PHY patch for Linux 6.12." + match.group(1))


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    fix_bandix(root)
    fix_rockchip(root)
