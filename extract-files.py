#!/usr/bin/env python3
import os
import sys
import subprocess
import tempfile
import shutil

EXTRACT_OTA = "../../../prebuilts/extract-tools/linux-x86/bin/ota_extractor"
MKDTBOIMG = "../../../system/libufdt/utils/src/mkdtboimg.py"
UNPACKBOOTIMG = "../../../system/tools/mkbootimg/unpack_bootimg.py"

def run(cmd, **kwargs):
    print(f"[RUN] {' '.join(cmd)}")
    subprocess.check_call(cmd, **kwargs)

def usage():
    print("Usage: ./extract-files.py <rom-zip>")
    sys.exit(1)

def check_file(path):
    if not os.path.isfile(path):
        print(f"Missing {path}, are you on the correct directory?")
        sys.exit(1)

def main():
    if len(sys.argv) < 2:
        usage()

    ROM_ZIP = sys.argv[1]
    if not os.path.isfile(ROM_ZIP):
        usage()

    # Validate required binaries
    check_file(UNPACKBOOTIMG)
    check_file(EXTRACT_OTA)

    # Clean & recreate dirs
    for d in [
        "./modules/vendor_dlkm",
        "./modules/system_dlkm",
        "./modules/vendor_boot",
        "./images",
        "./images/dtbs",
    ]:
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d, exist_ok=True)

    extract_out = tempfile.mkdtemp()
    print(f"Using {extract_out} as working directory")

    # Extract payload.bin
    print(f"Extracting payload from {ROM_ZIP}")
    run(["unzip", ROM_ZIP, "payload.bin", "-d", extract_out])

    # Extract OTA images
    print("Extracting OTA images")
    run([
        EXTRACT_OTA,
        "-payload", f"{extract_out}/payload.bin",
        "-output_dir", extract_out,
        "-partitions", "boot,dtbo,vendor_boot,vendor_dlkm,system_dlkm"
    ])

    # BOOT
    print("Extracting kernel from boot.img")
    out = f"{extract_out}/boot-out"
    os.makedirs(out, exist_ok=True)
    run([
        UNPACKBOOTIMG,
        "--boot_img", f"{extract_out}/boot.img",
        "--out", out,
        "--format", "mkbootimg"
    ])
    shutil.copy(f"{out}/kernel", "./images/kernel")

    # VENDOR_BOOT
    print("Extracting vendor_boot ramdisk and modules")
    out = f"{extract_out}/vendor_boot-out"
    os.makedirs(out, exist_ok=True)
    run([
        UNPACKBOOTIMG,
        "--boot_img", f"{extract_out}/vendor_boot.img",
        "--out", out,
        "--format", "mkbootimg"
    ])

    ramdisk_dir = f"{out}/ramdisk"
    os.makedirs(ramdisk_dir, exist_ok=True)

    # Unpack vendor ramdisk
    run(["unlz4", f"{out}/vendor_ramdisk00", f"{out}/vendor_ramdisk"])
    run(["cpio", "-i", "-F", f"{out}/vendor_ramdisk"], cwd=ramdisk_dir)

    # Copy modules
    for root, dirs, files in os.walk(ramdisk_dir):
        for f in files:
            if f.endswith(".ko") or f.startswith("modules."):
                shutil.copy(os.path.join(root, f), "./modules/vendor_boot/")

    # VENDOR_DLKM
    print("Extracting vendor_dlkm modules")
    out = f"{extract_out}/vendor_dlkm"
    run(["fsck.erofs", f"--extract={out}", f"{extract_out}/vendor_dlkm.img"])

    for root, dirs, files in os.walk(f"{out}/lib"):
        for f in files:
            if f.endswith(".ko") or f.startswith("modules."):
                shutil.copy(os.path.join(root, f), "./modules/vendor_dlkm/")

    # SYSTEM_DLKM
    print("Extracting system_dlkm modules")
    out = f"{extract_out}/system_dlkm"
    run(["fsck.erofs", f"--extract={out}", f"{extract_out}/system_dlkm.img"])

    # Copy system_dlkm content
    src_mod_dir = f"{out}/lib/modules"
    if os.path.isdir(src_mod_dir):
        for item in os.listdir(src_mod_dir):
            shutil.copytree(os.path.join(src_mod_dir, item), f"./modules/system_dlkm/{item}", dirs_exist_ok=True)

    # Flattened DTBs if exist
    for item in ["flatten", "flattened"]:
        for f in [x for x in os.listdir(out) if x.startswith(item)]:
            src = os.path.join(out, f)
            dst = os.path.join("./modules/system_dlkm/", f)
            if os.path.isdir(src):
                shutil.copytree(src, dst, dirs_exist_ok=True)

    # Extract DTB & DTBO
    print("Extracting DTBO and DTBs")
    extract_dtb_py = f"{extract_out}/extract_dtb.py"
    run([
        "curl", "-sSL",
        "https://raw.githubusercontent.com/PabloCastellano/extract-dtb/master/extract_dtb/extract_dtb.py",
        "-o", extract_dtb_py
    ])

    dtb_src = f"{extract_out}/vendor_boot-out/dtb"
    dtb_out = f"{extract_out}/dtbs"

    run(["python3", extract_dtb_py, dtb_src, "-o", dtb_out])

    # Copy DTB files
    for f in os.listdir(dtb_out):
        if f.endswith(".dtb"):
            shutil.copy(os.path.join(dtb_out, f), "./images/dtbs/")

    # Copy dtbo.img
    shutil.copy(f"{extract_out}/dtbo.img", "./images/dtbo.img")

    # Cleanup
    shutil.rmtree(extract_out)
    print("Extracted files successfully")

if __name__ == "__main__":
    main()
