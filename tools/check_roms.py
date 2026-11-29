#!/usr/bin/env python3
"""check_roms.py -- are these the ROM files Vexonian needs, and are they packed the way the cartridge reads them?

    python3 tools/check_roms.py                      look in roms/
    python3 tools/check_roms.py FILE_OR_FOLDER ...   look at these zips / folders instead
    python3 tools/check_roms.py --build OUT.zip FILE_OR_FOLDER ...
                                                     write a complete bosco1.zip from whatever was found

The cartridge opens `bosco1.zip` and reads 13 files out of it BY NAME; it does not look in a second zip. MAME's
usual ("split") bosco1.zip holds only the 6 program ROMs that differ from the parent set, the other 7 are in
bosco.zip: that pair runs in MAME and gives ROM MISSING on the cartridge. This tool recognises every file by its
CRC-32 (the name does not matter), says what is missing, and with --build packs the 13 into one zip under the
names the cartridge asks for.

Nothing here contains ROM data: the table below is names, sizes and CRCs, as MAME 0.289 lists them for `bosco1`
("Bosconian - Star Destroyer (version 1, newer)") and for the 54xx device. Standard library only."""
import os
import sys
import zipfile

# (name on the cartridge, size, CRC-32, what it is)
BOSCO1 = [
    ("bos1_1.3n", 4096, 0x0D9920E7, "main CPU program 1"),
    ("bos1_2.3m", 4096, 0x2D8F3EBE, "main CPU program 2"),
    ("bos1_3.3l", 4096, 0xC80CCFA5, "main CPU program 3"),
    ("bos1_4b.3k", 4096, 0xA3F7F4AB, "main CPU program 4"),
    ("bos1_5c.3j", 4096, 0xA7C8E432, "second CPU program 1"),
    ("bos1_6.3h", 4096, 0x31B8C648, "second CPU program 2"),
    ("bos1_7.3e", 4096, 0xD45A4911, "third CPU program"),
    ("bos1-6.6b", 32, 0xD2B96FB0, "palette PROM"),
    ("bos1-5.4m", 256, 0x4E15D59C, "colour lookup PROM"),
    ("bos1-1.1d", 256, 0xDE2316C6, "sound waveform PROM"),
    ("bos1_9.5n", 4096, 0x09ACC978, "speech 1"),
    ("bos1_10.5m", 4096, 0xE571E959, "speech 2"),
    ("bos1_11.5k", 4096, 0x17AC9511, "speech 3"),
]
NAMCO54 = ("54xx.bin", 1024, 0xEE7357E0, "the 54xx noise chip's program")
SPLIT_ONLY = {"bos1_1.3n", "bos1_2.3m", "bos1_3.3l", "bos1_4b.3k", "bos1_5c.3j", "bos1_6.3h"}   # what a split bosco1.zip holds


def zips_in(paths):
    for p in paths:
        if os.path.isdir(p):
            for f in sorted(os.listdir(p)):
                if f.lower().endswith(".zip"):
                    yield os.path.join(p, f)
        else:
            yield p


def members(path):
    """[(name in the zip, size, crc)] or None if it is not a readable zip"""
    try:
        with zipfile.ZipFile(path) as z:
            return [(i.filename, i.file_size, i.CRC) for i in z.infolist() if not i.is_dir()]
    except (OSError, zipfile.BadZipFile):
        return None


def main(argv):
    out = None
    if "--build" in argv:
        k = argv.index("--build")
        if k + 1 >= len(argv):
            sys.exit("--build needs the name of the zip to write")
        out = argv[k + 1]
        argv = argv[:k] + argv[k + 2:]
    paths = argv or [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "roms")]

    found = {}                                   # crc -> (zip path, member name)
    cart_ready = None                            # a zip the cartridge can use as it is
    have54 = None
    looked = 0
    for zp in zips_in(paths):
        ms = members(zp)
        if ms is None:
            print(f"{zp}: not a zip file")
            continue
        looked += 1
        flat = {os.path.basename(n): (s, c) for n, s, c in ms if "/" not in n and "\\" not in n}
        for n, s, c in ms:
            found.setdefault((s, c), (zp, n))
        ok = [n for n, s, c, _ in BOSCO1 if flat.get(n) == (s, c)]
        present = [n for n, s, c, _ in BOSCO1 if (s, c) in {(ms_s, ms_c) for _, ms_s, ms_c in ms}]
        if flat.get(NAMCO54[0]) == (NAMCO54[1], NAMCO54[2]):
            have54 = zp
            print(f"{zp}: the 54xx program (54xx.bin, CRC {NAMCO54[2]:08x}): right file")
        elif any(os.path.basename(n) == NAMCO54[0] for n, _, _ in ms):
            print(f"{zp}: has a 54xx.bin, but not the one MAME 0.289 lists (want 1024 bytes, CRC {NAMCO54[2]:08x})")
        if not present:
            continue
        if len(ok) == len(BOSCO1):
            print(f"{zp}: complete, all 13 files the cartridge reads are in it under the right names")
            if os.path.basename(zp).lower() == "bosco1.zip":
                cart_ready = zp
            else:
                print(f"    the cartridge looks for the name bosco1.zip: rename a copy of this file")
        else:
            missing = [n for n, s, c, _ in BOSCO1 if n not in ok]
            kind = ""
            if set(ok) == SPLIT_ONLY:
                kind = " (a MAME split set: the other 7 are in the parent, bosco.zip)"
            print(f"{zp}: {len(ok)} of 13 under the cartridge's names{kind}")
            renamed = [n for n in missing if n in present]
            if renamed:
                print(f"    in it under another name or in a folder: {', '.join(renamed)}")

    if not looked:
        sys.exit(f"no zip files found in {', '.join(paths)}")
    missing = [(n, s, c, w) for n, s, c, w in BOSCO1 if (s, c) not in found]
    print()
    if missing:
        print("Not found in any of these zips:")
        for n, s, c, w in missing:
            print(f"    {n:12s} {s:5d} bytes  CRC {c:08x}  {w}")
        print("These are the files of MAME's bosco1 set (Bosconian - Star Destroyer, version 1, newer). Other versions")
        print("of Bosconian have different program ROMs and will not do.")
    elif cart_ready:
        print(f"Ready: copy {cart_ready} to the card's .roms/ folder.")
    else:
        print("All 13 files are here, but not in one bosco1.zip under the names the cartridge reads.")
        if not out:
            print("Run again with --build OUT.zip to pack them into one (for example --build roms/bosco1-full.zip),")
            print("then copy that to the card's .roms/ folder as bosco1.zip.")
    if have54:
        print(f"54xx: copy {have54} next to bosco1.zip as namco54.zip (optional: without it SOUND JACK uses a model of the chip).")
    else:
        print("54xx: no namco54.zip found. It is optional: without it SOUND JACK uses a model of the noise chip.")

    if out:
        if missing:
            sys.exit("--build: not written, files are missing (above)")
        if os.path.exists(out):
            sys.exit(f"--build: {out} exists already; choose another name")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for n, s, c, _ in BOSCO1:
                zp, member = found[(s, c)]
                with zipfile.ZipFile(zp) as src:
                    data = src.read(member)
                z.writestr(n, data)
        print(f"wrote {out}: copy it to the card's .roms/ folder as bosco1.zip. It is ROM data: do not commit or share it.")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
