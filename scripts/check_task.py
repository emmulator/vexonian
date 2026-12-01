#!/usr/bin/env python3
"""check_task.py N -- the gate for task N of docs/tasks/phase0.md. Prints GATE PASS or GATE FAIL.

Needs the user's own romset at roms/bosco1.zip (git-ignored; see roms/README.md).
"""
import hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile, zipfile, zlib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import gate_ref  # noqa: E402

ROMZIP = os.path.join(REPO, "roms", "bosco1.zip")
KIT = os.environ.get("UVMC2_KIT", os.path.join(REPO, "third_party", "uvmc2-starter-kit"))   # the pinned submodule
fails = []


def check(ok, msg):
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        fails.append(msg)
    return ok


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def read_png(path):
    """Minimal reader for the format task 2 mandates: 8-bit RGB, no interlace, filter 0 on every row."""
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG signature")
    pos, ihdr, idat = 8, None, b""
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    w, h, depth, ctype, _, _, interlace = ihdr
    if (depth, ctype, interlace) != (8, 2, 0):
        raise ValueError(f"want 8-bit RGB no interlace, got depth {depth} type {ctype} interlace {interlace}")
    raw = zlib.decompress(idat)
    stride = 1 + 3 * w
    if len(raw) != stride * h:
        raise ValueError("image data length does not match IHDR")
    rows = []
    for y in range(h):
        line = raw[y * stride:(y + 1) * stride]
        if line[0] != 0:
            raise ValueError(f"row {y} uses filter {line[0]}, task requires filter 0")
        rows.append(line[1:])
    return w, h, rows


GREY = {0: (0, 0, 0), 1: (85, 85, 85), 2: (170, 170, 170), 3: (255, 255, 255)}
GAP = (128, 0, 128)


def sheet_matches(path, tiles, tile_w, cols, scale=4, gap=2):
    """Compare every pixel of a sheet with the reference tiles (list of 2-D index arrays)."""
    rows_n = (len(tiles) + cols - 1) // cols
    cell = tile_w * scale
    want_w = cols * cell + (cols + 1) * gap
    want_h = rows_n * cell + (rows_n + 1) * gap
    w, h, rows = read_png(path)
    if (w, h) != (want_w, want_h):
        return f"size {w}x{h}, want {want_w}x{want_h}"
    bad = 0
    for y in range(h):
        for x in range(w):
            gy, gx = y % (cell + gap), x % (cell + gap)
            if gy < gap or gx < gap:
                want = GAP
            else:
                code = (y // (cell + gap)) * cols + (x // (cell + gap))
                want = GREY[tiles[code][(gy - gap) // scale][(gx - gap) // scale]]
            if tuple(rows[y][3 * x:3 * x + 3]) != want:
                bad += 1
    return None if bad == 0 else f"{bad} pixels differ from the reference"


def task2():
    tool = os.path.join(REPO, "tools", "atlas.py")
    if not check(os.path.isfile(tool), "tools/atlas.py exists"):
        return
    src = open(tool).read()
    check(not re.search(r"gate_ref|scripts[./]", src), "tools/atlas.py does not use scripts/ (the gate's reference)")
    check(not re.search(r"^\s*(import|from)\s+(PIL|numpy|png)\b", src, re.M), "tools/atlas.py uses the standard library only")
    if not check(os.path.isfile(ROMZIP), "roms/bosco1.zip present (your own romset)"):
        return
    z = zipfile.ZipFile(ROMZIP)
    chars = [gate_ref.decode(z.read("bos1_14.5d"), gate_ref.CHAR, c) for c in range(256)]
    sprites = [gate_ref.decode(z.read("bos1_13.5e"), gate_ref.SPR, c) for c in range(64)]

    tmp = tempfile.mkdtemp(prefix="vex-gate2-")
    try:
        outs = []
        for run in ("a", "b"):
            out = os.path.join(tmp, run)
            r = subprocess.run([sys.executable, tool, "--zip", ROMZIP, "--out", out], capture_output=True, text=True)
            check(r.returncode == 0, f"run {run}: exit 0 (got {r.returncode}) {r.stderr.strip()[:200]}")
            outs.append(out)
        names = ["chars.png", "sprites.png", "atlas.json"]
        for n in names:
            pa, pb = (os.path.join(o, n) for o in outs)
            if check(os.path.isfile(pa) and os.path.isfile(pb), f"{n} written"):
                check(sha(pa) == sha(pb), f"{n} identical on two runs")
        a = outs[0]
        if os.path.isfile(os.path.join(a, "atlas.json")):
            j = json.load(open(os.path.join(a, "atlas.json")))
            flat_c = [[v for row in t for v in row] for t in chars]
            flat_s = [[v for row in t for v in row] for t in sprites]
            check(len(j.get("chars", [])) == 256 and all(len(t) == 64 for t in j["chars"]), "atlas.json: 256 chars x 64 pixels")
            check(len(j.get("sprites", [])) == 64 and all(len(t) == 256 for t in j["sprites"]), "atlas.json: 64 sprites x 256 pixels")
            bc = sum(1 for i, t in enumerate(j.get("chars", [])[:256]) if t != flat_c[i])
            bs = sum(1 for i, t in enumerate(j.get("sprites", [])[:64]) if t != flat_s[i])
            check(bc == 0, f"atlas.json chars match the reference decode ({bc} of 256 differ)")
            check(bs == 0, f"atlas.json sprites match the reference decode ({bs} of 64 differ)")
            src_info = j.get("source", {})
            check(src_info.get("chars_crc") == "a956d3c5" and src_info.get("sprites_crc") == "e869219c",
                  "atlas.json records the member CRCs a956d3c5 / e869219c")
        for n, tiles, tw, cols in (("chars.png", chars, 8, 16), ("sprites.png", sprites, 16, 8)):
            p = os.path.join(a, n)
            if os.path.isfile(p):
                try:
                    err = sheet_matches(p, tiles, tw, cols)
                except Exception as e:  # noqa: BLE001
                    err = str(e)
                check(err is None, f"{n} pixel-exact against the reference ({err or 'all pixels match'})")

        # a wrong or missing member must be refused, with nothing written
        for label, mutate in (("changed byte in bos1_14.5d", "flip"), ("bos1_13.5e missing", "drop")):
            bad = os.path.join(tmp, f"bad-{mutate}.zip")
            with zipfile.ZipFile(bad, "w") as zo:
                for info in z.infolist():
                    data = z.read(info.filename)
                    if mutate == "drop" and info.filename == "bos1_13.5e":
                        continue
                    if mutate == "flip" and info.filename == "bos1_14.5d":
                        data = bytes([data[0] ^ 0xFF]) + data[1:]
                    zo.writestr(info.filename, data)
            out = os.path.join(tmp, f"out-{mutate}")
            r = subprocess.run([sys.executable, tool, "--zip", bad, "--out", out], capture_output=True, text=True)
            written = os.listdir(out) if os.path.isdir(out) else []
            check(r.returncode == 2 and "romset" in r.stderr.lower() and not written,
                  f"{label}: exit 2, 'romset' in stderr, nothing written (exit {r.returncode}, wrote {written})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    readme = open(os.path.join(REPO, "prototype", "README.md")).read()
    check("tools/atlas.py" in readme, "prototype/README.md lists tools/atlas.py")


def task3():
    plug = os.path.join(REPO, "prototype", "mame-plugins", "vexdump")
    for f in ("init.lua", "plugin.json"):
        check(os.path.isfile(os.path.join(plug, f)), f"prototype/mame-plugins/vexdump/{f} exists")
    if fails:
        return
    check(json.load(open(os.path.join(plug, "plugin.json")))["plugin"]["name"] == "vexdump", "plugin.json names the plugin vexdump")
    if not check(os.path.isfile(ROMZIP), "roms/bosco1.zip present (your own romset)"):
        return
    first, last = 1076, 1135
    tmp = tempfile.mkdtemp(prefix="vex-gate3-", dir=os.path.join(REPO, "prototype", "out"))
    try:
        runs = []
        for run in ("a", "b"):
            d = os.path.join(tmp, run)
            env = dict(os.environ, VEXDUMP_DIR=d, VEXDUMP_START=str(first), VEXDUMP_END=str(last), VEXDUMP_EVERY="1")
            try:
                r = subprocess.run([os.path.join(REPO, "prototype", "run-mame.sh"), "vexdump", "-video", "none", "-sound", "none",
                                    "-nothrottle", "-seconds_to_run", "25"], env=env, capture_output=True, text=True, timeout=180)
                rc = r.returncode
            except subprocess.TimeoutExpired:
                rc = "timeout"
            check(rc == 0, f"run {run}: run-mame.sh vexdump exits 0 (got {rc})")
            runs.append(d)
        a = runs[0]
        idx_path = os.path.join(a, "index.json")
        if not check(os.path.isfile(idx_path), "index.json written"):
            return
        idx = json.load(open(idx_path))
        frames = idx.get("frames", [])
        check(idx.get("game") == "bosco1", "index.json game is bosco1")
        check([f.get("frame") for f in frames] == list(range(first, last + 1)),
              f"index.json lists frames {first}..{last} in order ({len(frames)} entries)")
        scroll, bad_spr, bad_bul, bad_png, bad_shape = [], 0, 0, 0, 0
        for f in frames:
            jp, pp = os.path.join(a, f.get("json", "?")), os.path.join(a, f.get("png", "?"))
            if not (os.path.isfile(jp) and os.path.isfile(pp)):
                bad_shape += 1
                continue
            try:
                w, h, _ = read_png_any(pp)
                if (w, h) != (288, 224):
                    bad_png += 1
            except Exception:  # noqa: BLE001
                bad_png += 1
            d = json.load(open(jp))
            vram = bytes.fromhex(d.get("vram", ""))
            shared = bytes.fromhex(d.get("shared", ""))
            regs = d.get("regs", {})
            if (d.get("frame") != f["frame"] or len(vram) != 0x1000 or len(shared) != 0x800
                    or len(regs.get("radarattr", [])) != 16 or len(regs.get("videolatch", [])) != 8):
                bad_shape += 1
                continue
            scroll.append((regs.get("scrollx"), regs.get("scrolly")))
            want_spr = []
            for i in range(6):
                b0, b1 = vram[0x3D4 + 2 * i], vram[0x3D5 + 2 * i]
                c0, c1 = vram[0xBD4 + 2 * i], vram[0xBD5 + 2 * i]
                want_spr.append({"code": b0 >> 2, "flipx": b0 & 1, "flipy": (b0 >> 1) & 1,
                                 "x": b1 - 2, "y": 240 - c0, "color": c1 & 0x3F})
            if d.get("sprites") != want_spr:
                bad_spr += 1
            want_bul = []
            for n in range(4, 16):
                attr = regs["radarattr"][n]
                want_bul.append({"n": n, "x": vram[0x3F0 + n] + ((~attr & 1) << 8) - 2,
                                 "y": 251 - vram[0xBF0 + n], "shape": ((attr & 0x0E) >> 1) ^ 7})
            if d.get("bullets") != want_bul:
                bad_bul += 1
        check(bad_shape == 0, f"every frame has its JSON and PNG with the required fields ({bad_shape} bad)")
        check(bad_png == 0, f"every snapshot is 288x224 ({bad_png} bad)")
        check(bad_spr == 0, f"sprites decoded from vram as specified ({bad_spr} frames differ)")
        check(bad_bul == 0, f"bullets decoded from vram + radarattr as specified ({bad_bul} frames differ)")
        want_scroll = [(59 + i, 0) for i in range(last - first + 1)]
        check(scroll == want_scroll, f"scroll taps: scrollx 59..118 one step per frame, scrolly 0 (got {scroll[:3]}...{scroll[-2:]})")
        same = 0
        for f in frames:
            pa, pb = os.path.join(runs[0], f.get("json", "?")), os.path.join(runs[1], f.get("json", "?"))
            if os.path.isfile(pa) and os.path.isfile(pb) and json.load(open(pa)) == json.load(open(pb)):
                same += 1
        check(same == len(frames) and same > 0, f"two runs give identical frame JSON ({same} of {len(frames)})")
        # without VEXDUMP_DIR the plugin must write nothing and not stop MAME
        env = {k: v for k, v in os.environ.items() if not k.startswith("VEXDUMP_")}
        r = subprocess.run([os.path.join(REPO, "prototype", "run-mame.sh"), "vexdump", "-video", "none", "-sound", "none",
                            "-nothrottle", "-seconds_to_run", "3"], env=env, capture_output=True, text=True, timeout=120)
        check(r.returncode == 0, f"without VEXDUMP_DIR: MAME still exits 0 (got {r.returncode})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    readme = open(os.path.join(REPO, "prototype", "README.md")).read()
    check("vexdump" in readme, "prototype/README.md describes vexdump")


def read_png_any(path):
    """Width and height from IHDR (any PNG)."""
    data = open(path, "rb").read(33)
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    w, h = struct.unpack(">II", data[16:24])
    return w, h, None


def read_png_rgb(path):
    """Any 8-bit RGB PNG (all five filter types): rows of (r, g, b) tuples."""
    d = open(path, "rb").read()
    pos, idat = 8, b""
    while pos < len(d):
        n, t = struct.unpack(">I4s", d[pos:pos + 8])
        b = d[pos + 8:pos + 8 + n]
        pos += 12 + n
        if t == b"IHDR":
            w, h = struct.unpack(">II", b[:8])
        elif t == b"IDAT":
            idat += b
    raw = zlib.decompress(idat)
    st, prev, rows = w * 3, bytearray(w * 3), []
    for y in range(h):
        f = raw[y * (st + 1)]
        line = bytearray(raw[y * (st + 1) + 1:(y + 1) * (st + 1)])
        for i in range(st):
            a = line[i - 3] if i >= 3 else 0
            b_ = prev[i]
            c = prev[i - 3] if i >= 3 else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b_) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b_) // 2) & 255
            elif f == 4:
                q = a + b_ - c
                pa, pb, pc = abs(q - a), abs(q - b_), abs(q - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b_ if pb <= pc else c)) & 255
        rows.append([tuple(line[3 * x:3 * x + 3]) for x in range(w)])
        prev = line
    return w, h, rows


def recon_metrics(pens, snap):
    """Learn pen -> RGB from the snapshot itself (most common colour per pen), then:
    match = share of drawn pixels whose snapshot colour is their pen's colour; unexplained = snapshot pixels
    that are not black where nothing was drawn (stars and bullets, which the rebuild leaves out)."""
    from collections import Counter, defaultdict
    cnt = defaultdict(Counter)
    for y in range(224):
        for x in range(288):
            cnt[pens[y][x]][snap[y][x]] += 1
    rgb = {p: c.most_common(1)[0][0] for p, c in cnt.items()}
    lit = ok = unexpl = 0
    for y in range(224):
        for x in range(288):
            p, s = pens[y][x], snap[y][x]
            if p == -1:
                unexpl += s != (0, 0, 0)
            else:
                lit += 1
                ok += s == rgb[p]
    return (ok / lit if lit else 0.0), lit, unexpl


def task4():
    tool = os.path.join(REPO, "tools", "recon.py")
    if not check(os.path.isfile(tool), "tools/recon.py exists"):
        return
    src = open(tool).read()
    check(not re.search(r"gate_ref|scripts[./]|check_task", src), "tools/recon.py does not use scripts/")
    check(not re.search(r"^\s*(import|from)\s+(PIL|numpy|png)\b", src, re.M), "tools/recon.py uses the standard library only")
    if not check(os.path.isfile(ROMZIP), "roms/bosco1.zip present (your own romset)"):
        return
    tmp = tempfile.mkdtemp(prefix="vex-gate4-", dir=os.path.join(REPO, "prototype", "out"))
    try:
        sets = [("scroll", 1076, 1135, 1, 25), ("table", 3300, 3330, 5, 60)]
        frames_total = 0
        for name, first, last, every, secs in sets:
            d = os.path.join(tmp, name)
            env = dict(os.environ, VEXDUMP_DIR=d, VEXDUMP_START=str(first), VEXDUMP_END=str(last), VEXDUMP_EVERY=str(every))
            subprocess.run([os.path.join(REPO, "prototype", "run-mame.sh"), "vexdump", "-video", "none", "-sound", "none",
                            "-nothrottle", "-seconds_to_run", str(secs)], env=env, capture_output=True, text=True, timeout=240)
            if not check(os.path.isfile(os.path.join(d, "index.json")), f"{name}: gate's own dump made"):
                continue
            r = subprocess.run([sys.executable, tool, d, "--zip", ROMZIP], capture_output=True, text=True, timeout=1200)
            check(r.returncode == 0, f"{name}: recon.py exits 0 (got {r.returncode}) {r.stderr.strip()[-300:]}")
            idx = json.load(open(os.path.join(d, "index.json")))["frames"]
            rep_path = os.path.join(d, "recon", "report.json")
            report = {}
            if check(os.path.isfile(rep_path), f"{name}: recon/report.json written"):
                report = {e["frame"]: e for e in json.load(open(rep_path)).get("frames", [])}
            worst, bad_shape, rep_off, low_lit, many_unexpl, nodiff = 1.0, 0, 0, 0, 0, 0
            for f in idx:
                fr = f["frame"]
                pp = os.path.join(d, "recon", f"f{fr}.json")
                if not os.path.isfile(pp):
                    bad_shape += 1
                    continue
                pens = json.load(open(pp)).get("pens", [])
                if (len(pens) != 224 or any(len(row) != 288 for row in pens)
                        or any(not (-1 <= p <= 31) for row in pens for p in row)):
                    bad_shape += 1
                    continue
                _, _, snap = read_png_rgb(os.path.join(d, f["png"]))
                m, lit, un = recon_metrics(pens, snap)
                worst = min(worst, m)
                low_lit += lit < 5000
                many_unexpl += un > 322
                e = report.get(fr)
                if not e or abs(e.get("match", -1) - m) > 0.0005 or e.get("lit") != lit or e.get("unexplained") != un:
                    rep_off += 1
                dp = os.path.join(d, "recon", f"f{fr}-diff.png")
                try:
                    w, h, _ = read_png_any(dp)
                    nodiff += (w, h) != (864, 224)
                except Exception:  # noqa: BLE001
                    nodiff += 1
                frames_total += 1
            n = len(idx)
            check(bad_shape == 0, f"{name}: every frame has recon/f<frame>.json with 224 x 288 pens in -1..31 ({bad_shape} bad)")
            check(worst >= 0.999, f"{name}: every frame matches its snapshot on >= 99.9 % of drawn pixels (worst {worst:.4%})")
            check(low_lit == 0, f"{name}: every frame draws >= 5000 pixels ({low_lit} frames below)")
            check(many_unexpl == 0, f"{name}: <= 322 lit snapshot pixels left unexplained per frame (stars/bullets) ({many_unexpl} frames over)")
            check(rep_off == 0, f"{name}: report.json agrees with the gate's numbers for all {n} frames ({rep_off} differ)")
            check(nodiff == 0, f"{name}: a 864x224 recon/f<frame>-diff.png for every frame ({nodiff} missing or wrong size)")
        check(frames_total == 67, f"67 frames checked ({frames_total})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    readme = open(os.path.join(REPO, "prototype", "README.md")).read()
    check("tools/recon.py" in readme, "prototype/README.md lists tools/recon.py")


READY = bytes([27, 14, 10, 13, 34])   # "READY" in the font (R E A D Y)


def panel_score(vram):
    """1UP score: panel row 5; the panel tilemap wraps, so screen order is columns 4-7 then 0-3 (digits in 5,6,7,0,1,2,3)."""
    s = ""
    for c in (5, 6, 7, 0, 1, 2, 3):
        i = c + 5 * 32
        if vram[i] <= 9 and (vram[0x800 + i] & 0x3F):
            s += str(vram[i])
    return int(s) if s else 0


def task5():
    plug = os.path.join(REPO, "prototype", "mame-plugins", "vexplay")
    for f in ("init.lua", "plugin.json"):
        check(os.path.isfile(os.path.join(plug, f)), f"prototype/mame-plugins/vexplay/{f} exists")
    if fails:
        return
    check(json.load(open(os.path.join(plug, "plugin.json")))["plugin"]["name"] == "vexplay", "plugin.json names the plugin vexplay")
    if not check(os.path.isfile(ROMZIP), "roms/bosco1.zip present (your own romset)"):
        return
    script = os.path.join(REPO, "prototype", "play", "round1.json")
    tmp = tempfile.mkdtemp(prefix="vex-gate5-", dir=os.path.join(REPO, "prototype", "out"))
    try:
        runs = []
        for run in ("a", "b"):
            d = os.path.join(tmp, run)
            env = dict(os.environ, VEXDUMP_DIR=d, VEXDUMP_START="3100", VEXDUMP_END="6000", VEXDUMP_EVERY="50",
                       VEXPLAY_SCRIPT=script)
            try:
                r = subprocess.run([os.path.join(REPO, "prototype", "run-mame.sh"), "vexdump,vexplay", "-video", "none",
                                    "-sound", "none", "-nothrottle", "-seconds_to_run", "110"],
                                   env=env, capture_output=True, text=True, timeout=400)
                rc = r.returncode
                lua_err = "LUA ERROR" in (r.stdout + r.stderr)
            except subprocess.TimeoutExpired:
                rc, lua_err = "timeout", False
            check(rc == 0 and not lua_err, f"run {run}: exits 0 with no LUA ERROR (got {rc}, lua error {lua_err})")
            runs.append(d)
        a = runs[0]
        if not check(os.path.isfile(os.path.join(a, "index.json")), "dump index written"):
            return
        idx = json.load(open(os.path.join(a, "index.json")))["frames"]
        check(len(idx) == 59 and idx[-1]["frame"] == 6000, f"59 dumped frames 3100..6000 ({len(idx)}, last {idx[-1]['frame'] if idx else None})")
        ready = [f["frame"] for f in idx if READY in bytes.fromhex(json.load(open(os.path.join(a, f["json"])))["vram"])[0x400:0x800]]
        check(any(3200 <= fr <= 3400 for fr in ready), f"'READY' shown after the scripted start (frames {ready[:4]})")
        score = panel_score(bytes.fromhex(json.load(open(os.path.join(a, idx[-1]["json"])))["vram"]))
        check(score >= 1000, f"1UP score at frame 6000 >= 1000 (got {score})")
        vis = tot = 0
        for f in idx:
            if f["frame"] < 3700:
                continue
            spr = json.load(open(os.path.join(a, f["json"])))["sprites"]
            tot += 1
            vis += any(s["code"] <= 5 and s["color"] and -16 < s["y"] < 240 for s in spr)
        check(tot and vis / tot >= 0.75, f"player ship visible in >= 75 % of frames from 3700 ({vis}/{tot})")
        same = sum(1 for f in idx if os.path.isfile(os.path.join(runs[1], f["json"]))
                   and json.load(open(os.path.join(runs[0], f["json"]))) == json.load(open(os.path.join(runs[1], f["json"]))))
        check(same == len(idx), f"two runs identical ({same} of {len(idx)} frames)")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("VEXDUMP_", "VEXPLAY_"))}
        r = subprocess.run([os.path.join(REPO, "prototype", "run-mame.sh"), "vexplay", "-video", "none", "-sound", "none",
                            "-nothrottle", "-seconds_to_run", "3"], env=env, capture_output=True, text=True, timeout=120)
        check(r.returncode == 0 and "LUA ERROR" not in r.stdout + r.stderr, f"without VEXPLAY_SCRIPT: exits 0, no LUA ERROR (got {r.returncode})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    readme = open(os.path.join(REPO, "prototype", "README.md")).read()
    check("vexplay" in readme and "play/round1.json" in readme, "prototype/README.md describes vexplay and play/round1.json")


IO = os.path.join(REPO, "prototype", "out", "io")
RUNS = ("attract", "session1", "session2")
ARM_GCC = os.path.expanduser("~/.local/opt/arm-gnu-toolchain-15.2.rel1-x86_64-arm-none-eabi/bin/arm-none-eabi-gcc")


def expected_reads(path):
    return sum(len(l.split()) - 3 for l in open(path) if l.startswith("T ") and l.split()[2] == "R")


def replay(model, path):
    r = subprocess.run([os.path.join(REPO, "cart", "build", "chip_replay"), model, path],
                       capture_output=True, text=True, timeout=600)
    last = (r.stdout.strip().splitlines() or [""])[-1]
    m = re.fullmatch(r"compared (\d+) bytes, (\d+) mismatches", last)
    return (int(m.group(1)), int(m.group(2))) if m else (None, None), r


def custom_gate(model, chips):
    """P1-4 / P1-5: the C model must answer every read in the reference traces exactly."""
    for run in RUNS:
        for chip in chips:
            if not os.path.exists(os.path.join(IO, f"{run}-a", "chips", f"{chip}.txt")):
                subprocess.run([sys.executable, os.path.join(REPO, "tools", "chip_streams.py"),
                                os.path.join(IO, f"{run}-a")], check=True, capture_output=True)
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/chip_replay"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/chip_replay builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    src = open(os.path.join(REPO, "cart", "src", "customs.c")).read()
    check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>", src),
          "cart/src/customs.c uses no stdio or heap (it runs on the cart)")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-ffreestanding", "-O2", "-std=gnu11", "-Wall",
                            "-Werror", "-c", "cart/src/customs.c", "-o", os.devnull, "-Icart/src"],
                           cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "customs.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
              ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    for run in RUNS:
        for chip in chips:
            path = os.path.join(IO, f"{run}-a", "chips", f"{chip}.txt")
            want = expected_reads(path)
            (n, bad), r = replay(model, path)
            if not check(n == want and bad == 0, f"{run} {chip}: {n} of {want} read bytes compared, {bad} mismatches"):
                print("\n".join(r.stdout.strip().splitlines()[:12]))
    # seen to fail: corrupt the inputs (51xx) or one written byte (50xx) and the replay must notice
    src_path = os.path.join(IO, "session2-a", "chips", f"{chips[0]}.txt")
    with tempfile.TemporaryDirectory() as td:
        mut = os.path.join(td, "mut.txt")
        lines = open(src_path).read().splitlines()
        out, done = [], 0
        for l in lines:
            p = l.split()
            if model == "51xx" and p[0] == "F" and 6000 <= int(p[1]) < 6600:
                p[2] = "f6"; p[3] = "fe"
            if model == "50xx" and p[0] == "T" and p[2] == "W" and len(p) > 3 and done < 40:
                p[3] = f"{int(p[3], 16) ^ 0x01:02x}"; done += 1
            out.append(" ".join(p))
        open(mut, "w").write("\n".join(out) + "\n")
        (n, bad), _ = replay(model, mut)
        check(bad is not None and bad > 0, f"a corrupted copy of session2 {chips[0]} is caught ({bad} mismatches)")


def task14():
    custom_gate("51xx", ["51xx"])


def task15():
    custom_gate("50xx", ["50xx_1", "50xx_2"])


def read_strokes(path):
    frames, cur = {}, None
    for line in open(path):
        p = line.split()
        if not p:
            continue
        if p[0] == "F":
            cur = frames.setdefault(int(p[1]), [])
        elif p[0] == "S" and cur is not None:
            cur.append(tuple(float(v) for v in p[1:5]) + (int(p[5]),))
    return frames


def compare_strokes(want, got, tol=0.5):
    exact, bad = 0, []
    for f, w in want.items():
        g = got.get(f)
        ok = g is not None and len(g) == len(w) and all(
            a[4] == b[4] and max(abs(a[i] - b[i]) for i in range(4)) <= tol for a, b in zip(w, g))
        if ok:
            exact += 1
        else:
            bad.append(f)
    return exact, bad


def task17():
    """P1-7: the C renderer draws what tools/vector_frame.py draws."""
    vec = os.path.join(REPO, "prototype", "out", "session2", "vector")
    if not os.path.exists(os.path.join(vec, "frames.txt")):
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "vector_frame.py"),
                        os.path.join(REPO, "prototype", "out", "session2"), "--export", "--sheet", "2"],
                       check=True, capture_output=True)
    hdr = os.path.join(REPO, "cart", "src", "art_tables.h")
    before = open(hdr).read() if os.path.exists(hdr) else None
    r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "art_to_c.py")], cwd=REPO, capture_output=True, text=True)
    check(r.returncode == 0 and before is not None and open(hdr).read() == before,
          "tools/art_to_c.py regenerates cart/src/art_tables.h identically (committed header is current)")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/render_replay"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/render_replay builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    src = open(os.path.join(REPO, "cart", "src", "render.c")).read()
    check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/render.c uses no stdio, heap or floating point")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/render.c", "-o", os.devnull, "-Icart/src"],
                           cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "render.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
              ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    want = read_strokes(os.path.join(vec, "strokes.txt"))
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "got.txt")
        r = subprocess.run([os.path.join(REPO, "cart", "build", "render_replay"), os.path.join(vec, "frames.txt"), out],
                           capture_output=True, text=True, timeout=600)
        got = read_strokes(out) if r.returncode == 0 and os.path.exists(out) else {}
        exact, bad = compare_strokes(want, got)
        nw = sum(len(v) for v in want.values()); ng = sum(len(v) for v in got.values())
        if not check(exact >= int(0.999 * len(want)) and abs(ng - nw) <= nw // 2000,
                     f"{exact} of {len(want)} frames stroke-for-stroke equal (need 99.9 %); strokes {ng} vs {nw}"):
            print("  first differing frames:", bad[:10])
        # seen to fail: shift the playfield scroll in a copy of the input
        mut = os.path.join(td, "mut.txt")
        with open(mut, "w") as fh:
            for line in open(os.path.join(vec, "frames.txt")):
                if line.startswith("R "):
                    p = line.split(); line = f"R {(int(p[1]) + 3) % 256} {p[2]}\n"
                fh.write(line)
        out2 = os.path.join(td, "mut_out.txt")
        subprocess.run([os.path.join(REPO, "cart", "build", "render_replay"), mut, out2], capture_output=True, timeout=600)
        e2, _ = compare_strokes(want, read_strokes(out2) if os.path.exists(out2) else {})
        check(e2 < 0.9 * len(want), f"a copy with the scroll shifted by 3 px is caught ({e2} frames still equal)")


def task18():
    """P1-7b: the C HUD and playfield text draw what tools/hud.py draws."""
    vec = os.path.join(REPO, "prototype", "out", "session2", "vector")
    frames = os.path.join(vec, "frames.txt")
    if not os.path.exists(frames):
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "vector_frame.py"),
                        os.path.join(REPO, "prototype", "out", "session2"), "--export", "--sheet", "2"],
                       check=True, capture_output=True)
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/hud.py", "tools/vector_frame.py",
                        "tools/art_sheet.py", "prototype/art/designs.json"], cwd=REPO)
    check(r.returncode == 0, "the references (tools/hud.py, vector_frame.py, art_sheet.py, designs.json) are unchanged")
    hud_ref = os.path.join(vec, "hud.txt")
    subprocess.run([sys.executable, os.path.join(REPO, "tools", "hud.py"), frames, hud_ref], check=True, capture_output=True)
    hdr = os.path.join(REPO, "cart", "src", "art_tables.h")
    before = open(hdr).read() if os.path.exists(hdr) else None
    r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "art_to_c.py")], cwd=REPO, capture_output=True, text=True)
    check(r.returncode == 0 and before is not None and open(hdr).read() == before,
          "tools/art_to_c.py regenerates cart/src/art_tables.h identically (committed header is current)")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/hud_replay", "build/render_replay"],
                       capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/hud_replay build/render_replay builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    src = open(os.path.join(REPO, "cart", "src", "hud.c")).read()
    check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/hud.c uses no stdio, heap or floating point")
    kit_sdk = os.path.join(KIT, "sdk/uvm2-sdk")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/hud.c", "-o", os.devnull, "-Icart/src",
                            "-I" + kit_sdk], cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "hud.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
              ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    want = read_strokes(hud_ref)
    z = zipfile.ZipFile(ROMZIP)
    with tempfile.TemporaryDirectory() as td:
        pal, lut = os.path.join(td, "pal.bin"), os.path.join(td, "lut.bin")
        open(pal, "wb").write(z.read("bos1-6.6b"))
        open(lut, "wb").write(z.read("bos1-5.4m"))
        tool = os.path.join(REPO, "cart", "build", "hud_replay")

        def run(fr, lutp, name):
            out = os.path.join(td, name)
            r = subprocess.run([tool, fr, pal, lutp, out], capture_output=True, text=True, timeout=600)
            return read_strokes(out) if r.returncode == 0 and os.path.exists(out) else {}
        got = run(frames, lut, "got.txt")
        exact, bad = compare_strokes(want, got)
        nw = sum(len(v) for v in want.values()); ng = sum(len(v) for v in got.values())
        if not check(exact >= int(0.999 * len(want)) and abs(ng - nw) <= nw // 2000,
                     f"{exact} of {len(want)} frames stroke-for-stroke equal to tools/hud.py (need 99.9 %); strokes {ng} vs {nw}"):
            print("  first differing frames:", bad[:10])
        # seen to fail (1): a colour table with every pen black hides all text
        dark = os.path.join(td, "dark.bin")
        open(dark, "wb").write(bytes(256))
        e1, _ = compare_strokes(want, run(frames, dark, "dark.txt"))
        check(e1 < 0.1 * len(want), f"an all-black colour PROM is caught ({e1} frames still equal)")
        # seen to fail (2): panel rows 3 and 5 (high score and score) swapped in a copy of the input
        mut = os.path.join(td, "mut.txt")
        with open(mut, "w") as fh:
            for line in open(frames):
                if line.startswith("V "):
                    v = bytearray.fromhex(line.split()[1])
                    for base in (0, 0x800):
                        a, b = base + 3 * 32, base + 5 * 32
                        v[a:a + 32], v[b:b + 32] = v[b:b + 32], v[a:a + 32]
                    line = "V " + v.hex() + "\n"
                fh.write(line)
        e2, _ = compare_strokes(want, run(mut, lut, "mut_out.txt"))
        check(e2 < 0.9 * len(want), f"a copy with the score and high-score rows swapped is caught ({e2} frames still equal)")


def task19():
    """Phase 2 SPEAKER mode: the C AY mapping writes what tools/ay_frames.py writes, byte for byte."""
    log = os.path.join(REPO, "prototype", "out", "sound", "session2.txt")
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/ay_frames.py"], cwd=REPO)
    check(r.returncode == 0, "the reference tools/ay_frames.py is unchanged")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/ay_replay"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/ay_replay builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    src = open(os.path.join(REPO, "cart", "src", "ay_map.c")).read()
    check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/ay_map.c uses no stdio, heap or floating point")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/ay_map.c", "-o", os.devnull, "-Icart/src"],
                           cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "ay_map.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
              ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    tool = os.path.join(REPO, "cart", "build", "ay_replay")
    with tempfile.TemporaryDirectory() as td:
        def both(logp):
            want, got = os.path.join(td, "want.txt"), os.path.join(td, "got.txt")
            subprocess.run([sys.executable, os.path.join(REPO, "tools", "ay_frames.py"), logp, want], check=True)
            r = subprocess.run([tool, logp, got], capture_output=True, text=True, timeout=300)
            w = open(want).read().splitlines()
            g = open(got).read().splitlines() if r.returncode == 0 and os.path.exists(got) else []
            same = sum(1 for a, b in zip(w, g) if a == b)
            return w, g, same
        w, g, same = both(log)
        if not check(len(g) == len(w) and same == len(w), f"{same} of {len(w)} frames identical to tools/ay_frames.py (need all; got {len(g)} lines)"):
            bad = [i for i, (a, b) in enumerate(zip(w, g)) if a != b][:5]
            for i in bad:
                print("   want", w[i], "\n   got ", g[i])
        # seen to fail: the C output compared against a reference fed different noise bytes must differ
        mut = os.path.join(td, "mut.txt")
        with open(mut, "w") as fh:
            for line in open(log):
                if line.startswith("N ") and line.split()[2] == "50":
                    line = line.replace(" 50", " 20")
                fh.write(line)
        want_mut = os.path.join(td, "want_mut.txt")
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "ay_frames.py"), mut, want_mut], check=True)
        wm = open(want_mut).read().splitlines()
        diff = sum(1 for a, b in zip(wm, g) if a != b)
        check(diff > 1000, f"the comparison can fail: shots turned into type-B noise change {diff} frames")


HOST_RUN = os.path.join(REPO, "cart", "build", "host_run")


def host_run(iodir, frames, env=None, timeout=900):
    e = dict(os.environ, **(env or {}))
    return subprocess.run([HOST_RUN, ROMZIP, "run", iodir, str(frames)], cwd=os.path.join(REPO, "cart"),
                          capture_output=True, text=True, timeout=timeout, env=e)


def read_stats(path):
    """host_run HOST_STATS: frame irq_main irq_sub nmi_main nmi_sub nmi_sub2"""
    return [tuple(int(v) for v in l.split()) for l in open(path) if l.strip()]


def stall_report(stats, start=860):
    """longest run of frames (from `start`) without a main IRQ, a sub IRQ, and a sub 06xx NMI"""
    gaps, last = [0, 0, 0], [start - 1] * 3
    for row in stats:
        f = row[0]
        if f < start:
            continue
        for i, col in enumerate((1, 2, 4)):
            if row[col] > 0:
                last[i] = f
            gaps[i] = max(gaps[i], f - last[i])
    return gaps


def play_script(path, frames, coin=1300, start=1400):
    """inputs for a scripted game: a coin, a 1-player start, then the stick turning and fire tapping"""
    dirs = [0xFE, 0xFD, 0xFB, 0xF7]          # IN0 low nibble: the four stick directions
    with open(path, "w") as fh:
        fh.write("# frame :DSWA :DSWB :IN0 :IN1\n")
        for f in range(frames + 2):
            in0, in1 = 0xFF, 0xFF
            if coin is not None and coin <= f < coin + 12:
                in1 &= ~0x10                   # coin 1
            if start <= f < start + 10:
                in1 &= ~0x04                   # start 1
            if f >= start + 100:
                in0 = dirs[(f // 90) % 4]
                if f % 12 < 6:
                    in1 &= ~0x01               # fire
            fh.write(f"{f} f7 a7 {in0:02x} {in1:02x}\n")


def task20():
    """Census of sprite codes with no art (explosions, score pop-ups): counts and episodes match the gate's own."""
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import vector_frame as V
    runs = [os.path.join(REPO, "prototype", "out", r) for r in ("session1", "session2")]
    tool = os.path.join(REPO, "tools", "sprite_census.py")
    if not check(os.path.exists(tool), "tools/sprite_census.py exists"):
        return
    want, seq = {}, {}          # code -> n; (run, slot) -> [(index, frame, code or None)]
    unmapped = 0
    for rd in runs:
        fs = sorted((int(f[1:-5]), f) for f in os.listdir(rd) if re.fullmatch(r"f\d+\.json", f))
        for idx, (fr, f) in enumerate(fs):
            d = json.load(open(os.path.join(rd, f)))
            for slot, sp in enumerate(d["sprites"]):
                vis = sp["color"] and -16 < sp["y"] - 16 < 224 and -16 < sp["x"] < 224
                if vis:
                    want[sp["code"]] = want.get(sp["code"], 0) + 1
                    if sp["code"] not in V.SPRITE_FAMILY:
                        unmapped += 1
    with tempfile.TemporaryDirectory() as td:
        outs = []
        for k in range(2):
            o = os.path.join(td, f"c{k}.txt")
            r = subprocess.run([sys.executable, tool, o] + runs, cwd=REPO, capture_output=True, text=True, timeout=900)
            outs.append(open(o).read() if r.returncode == 0 and os.path.exists(o) else None)
        if not check(outs[0] is not None, "the census runs"):
            print(r.stderr[-1500:])
            return
        check(outs[0] == outs[1], "two runs give identical output")
        lines = [l.split() for l in outs[0].splitlines() if l.strip()]
        got = {int(p[1]): int(p[2]) for p in lines if p[0] == "C"}
        check(got == want and len(want) == 41, f"C lines equal the gate's counts ({len(got)} codes, gate {len(want)}; need 41)")
        qs = [p for p in lines if p[0] == "Q"]
        idx_of = {}
        for rd in runs:
            fs = sorted(int(f[1:-5]) for f in os.listdir(rd) if re.fullmatch(r"f\d+\.json", f))
            idx_of[os.path.basename(rd)] = {fr: i for i, fr in enumerate(fs)}
        total, ok_codes, ok_gap, last = 0, True, True, {}
        for p in qs:
            run, slot, a, b = p[1], int(p[2]), int(p[3]), int(p[4])
            ia, ib = idx_of[run][a], idx_of[run][b]
            total += ib - ia + 1
            ok_codes &= all(int(c) not in V.SPRITE_FAMILY for c in p[6].split(","))
            if (run, slot) in last and ia <= last[(run, slot)] + 1:
                ok_gap = False
            last[(run, slot)] = ib
        check(total == unmapped == 1032, f"Q episodes cover {total} dumps (art-less sightings {unmapped}; need 1032)")
        check(ok_codes and ok_gap and len(qs) > 0, f"{len(qs)} episodes: codes all art-less, no two of one slot adjacent")
        ps = [p for p in lines if p[0] == "P"]
        check(sum(int(p[1]) for p in ps) == len(qs), f"P counts sum to the {len(qs)} episodes")


def task21():
    """Stations found by any of their tiles (votes), not only by the core: same in the reference and render.c."""
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import importlib
    import vector_frame as V
    importlib.reload(V)
    if not check(hasattr(V, "find_stations"), "vector_frame.find_stations exists"):
        return

    def cores(v):
        out = []
        for i in range(1024):
            if v[0x400 + i] in V.DOOR_TILES and V.visible_tile(v, i) and v[0x400 + ((i // 32 - 1) % 32) * 32 + i % 32] not in V.DOOR_TILES:
                a = ((i // 32 - 3) % 32, (i % 32 - 4) % 32)
                if a not in out:
                    out.append(a)
        return out

    def votes(v):
        n = {}
        for i in range(1024):
            c = v[0x400 + i]
            if c in V.STATION_TILE_OFFSETS and V.visible_tile(v, i):
                for a, b in V.STATION_TILE_OFFSETS[c]:
                    k = ((i // 32 - a) % 32, (i % 32 - b) % 32)
                    n[k] = n.get(k, 0) + 1
        return n

    def overlap(p, q):
        return min((p[0] - q[0]) % 32, (q[0] - p[0]) % 32) < 8 and min((p[1] - q[1]) % 32, (q[1] - p[1]) % 32) < 9

    core_ok = no_overlap = vote_ok = True
    added = confirmed = rec = miss = 0
    for run in ("session1", "session2"):
        rd = os.path.join(REPO, "prototype", "out", run)
        fs = sorted((int(f[1:-5]), f) for f in os.listdir(rd) if re.fullmatch(r"f\d+\.json", f))
        seen, data = {}, []
        for fr, f in fs:
            d = json.load(open(os.path.join(rd, f)))
            v = bytes.fromhex(d["vram"])
            st = V.find_stations(v)
            cs = [(s[0], s[1]) for s in st if s[3]]
            vs = [(s[0], s[1]) for s in st if not s[3]]
            core_ok &= cs == cores(v)
            allst = cs + vs
            no_overlap &= all(not overlap(allst[i], allst[j]) for i in range(len(allst)) for j in range(i + 1, len(allst)))
            if vs:
                n = votes(v)
                vote_ok &= all(n.get(a, 0) >= 4 for a in vs)
            for a in cs:
                seen.setdefault(a, []).append(fr)
            pods_on = not cs and any(v[0x400 + i] in (192, 209, 229) and V.visible_tile(v, i)
                                     and all(0 <= t < 224 for t in V.tile_screen(i // 32, i % 32, d["regs"])) for i in range(1024))
            data.append((fr, vs, pods_on))
        for fr, vs, pods_on in data:
            for a in vs:
                added += 1
                confirmed += any(abs(g - fr) <= 300 for g in seen.get(a, []))
            if pods_on:
                rec += bool(vs)
                miss += not vs
    check(core_ok, "core stations equal the gate's core rule in every frame")
    check(no_overlap and vote_ok, "no two stations overlap; every voted station has at least 4 votes")
    check(rec >= 280, f"no-core frames with a pod on screen: {rec} get a voted station, {miss} don't (need >= 280)")
    check(added > 0 and confirmed >= 0.9 * added,
          f"{confirmed} of {added} voted stations confirmed by a core at the same anchor within 300 frames (need 90 %)")
    # the renderer checks, against a freshly exported reference
    vec = os.path.join(REPO, "prototype", "out", "session2", "vector")
    shutil.rmtree(vec, ignore_errors=True)
    task17()


def task22():
    """The starfield: C port == tools/starfield.py on the emulator's register log; drawn on the cart."""
    ref = os.path.join(REPO, "tools", "starfield.py")
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/starfield.py"], cwd=REPO)
    check(r.returncode == 0, "the reference tools/starfield.py is unchanged")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/star_replay", "build/host_run", "build/cart_sim"],
                       capture_output=True, text=True)
    if not check(r.returncode == 0, "make builds build/star_replay, build/host_run and build/cart_sim"):
        print(r.stdout[-1500:], r.stderr[-1500:])
        return
    src_path = os.path.join(REPO, "cart", "src", "starfield.c")
    src = open(src_path).read() if os.path.exists(src_path) else ""
    check(src and not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/starfield.c exists and uses no stdio, heap or floating point")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-Icart/src", "-c", "cart/src/starfield.c", "-o", os.devnull],
                           cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "starfield.c compiles for the cart" + ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    with tempfile.TemporaryDirectory() as td:
        regs = os.path.join(td, "regs.txt")
        iodir = os.path.join(IO, "session2-a")
        frames = sum(1 for l in open(os.path.join(iodir, "ports.txt")) if not l.startswith("#")) - 1
        host_run(iodir, frames, {"HOST_STARREGS": regs})
        rows = [l.split() for l in open(regs)] if os.path.exists(regs) else []
        ok = len(rows) == frames and all(len(p) == 5 for p in rows)
        check(ok and any(p[2] == "1" for p in rows) and len({p[1] for p in rows}) >= 3,
              f"HOST_STARREGS: {len(rows)} lines for {frames} frames, starfield turned on, "
              f"{len({p[1] for p in rows}) if rows else 0} starcontrol values (need >= 3)")
        want, got = os.path.join(td, "want.txt"), os.path.join(td, "got.txt")
        subprocess.run([sys.executable, ref, "replay", regs, want], check=True)
        subprocess.run([os.path.join(REPO, "cart", "build", "star_replay"), regs, got], capture_output=True, timeout=600)
        wl = open(want).read().splitlines()
        gl = open(got).read().splitlines() if os.path.exists(got) else []
        stars = sum(1 for l in wl if l.startswith("S"))
        check(wl == gl and stars > 100000, f"star_replay equals starfield.py replay ({len(gl)} of {len(wl)} lines; {stars} stars)")
        # seen to fail: a reference with PRE[0] = 21
        mut = os.path.join(td, "mut.py")
        open(mut, "w").write(open(ref).read().replace("PRE = (22, 23,", "PRE = (21, 23,", 1))
        mout = os.path.join(td, "mut.txt")
        subprocess.run([sys.executable, mut, "replay", regs, mout], check=True)
        def per_frame(lines):
            fr, cur = {}, None
            for l in lines:
                if l.startswith("F"):
                    cur = fr.setdefault(l, [])
                elif cur is not None:
                    cur.append(l)
            return fr
        a, b = per_frame(wl), per_frame(open(mout).read().splitlines())
        diff = sum(1 for k in a if a[k] != b.get(k))
        check(diff > 1000, f"a reference with PRE[0] = 21 differs in {diff} frames (need > 1000)")
    r = subprocess.run([os.path.join(REPO, "cart", "build", "cart_sim"), ROMZIP, "3000"], cwd=os.path.join(REPO, "cart"),
                       capture_output=True, text=True, timeout=900)
    check(r.returncode == 0 and "ok:" in r.stdout, "cart_sim runs 3000 Vectrex frames: " + (r.stdout.strip().splitlines() or ["(nothing)"])[-1])
    main_src = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    check(all(k in main_src for k in ("starfield_init", "starfield_frame", "starfield_draw")),
          "main.c calls starfield_init, starfield_frame and starfield_draw")


def task23():
    """JACK part 1: the WSG in C == tools/wsg.py on session 2's log; jack glue; wired behind SOUND_JACK."""
    import zipfile
    ref = os.path.join(REPO, "tools", "wsg.py")
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/wsg.py"], cwd=REPO)
    check(r.returncode == 0, "the reference tools/wsg.py is unchanged")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/wsg_replay", "build/cart_sim", "build/cart_sim_jack"],
                       capture_output=True, text=True)
    if not check(r.returncode == 0, "make builds build/wsg_replay, build/cart_sim and build/cart_sim_jack"):
        print(r.stdout[-1500:], r.stderr[-1500:])
        return
    src_path = os.path.join(REPO, "cart", "src", "wsg.c")
    src = open(src_path).read() if os.path.exists(src_path) else ""
    check(src and not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/wsg.c exists and uses no stdio, heap or floating point")
    jsrc_path = os.path.join(REPO, "cart", "src", "sound_jack.c")
    jsrc = open(jsrc_path).read() if os.path.exists(jsrc_path) else ""
    check(jsrc and not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>", jsrc),
          "cart/src/sound_jack.c exists and uses no stdio or heap")
    if os.path.exists(ARM_GCC):
        for f in ("cart/src/wsg.c", "cart/src/sound_jack.c"):
            r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                                "-std=gnu11", "-Wall", "-Werror", "-Icart/src",
                                "-Ithird_party/uvmc2-starter-kit/sdk/uvm2-sdk", "-c", f, "-o", os.devnull],
                               cwd=REPO, capture_output=True, text=True)
            check(r.returncode == 0, f + " compiles for the cart" + ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    log = os.path.join(REPO, "prototype", "out", "sound", "session2.txt")
    with tempfile.TemporaryDirectory() as td:
        prom = os.path.join(td, "bos1-1.1d")
        open(prom, "wb").write(zipfile.ZipFile(ROMZIP).read("bos1-1.1d"))
        want, got = os.path.join(td, "want.raw"), os.path.join(td, "got.raw")
        subprocess.run([sys.executable, ref, "raw", ROMZIP, log, want], check=True)
        subprocess.run([os.path.join(REPO, "cart", "build", "wsg_replay"), prom, log, got], capture_output=True, timeout=600)
        w = open(want, "rb").read()
        g = open(got, "rb").read() if os.path.exists(got) else b""
        first = next((i // 2 for i in range(0, min(len(w), len(g)), 2) if w[i:i + 2] != g[i:i + 2]), None)
        check(w == g and len(w) // 2 > 8000000,
              f"wsg_replay equals wsg.py raw ({len(g) // 2} of {len(w) // 2} samples"
              + ("" if first is None else f"; first difference at sample {first}, frame {first // 528}") + ")")
        mut = os.path.join(td, "mut.py")
        open(mut, "w").write(open(ref).read().replace("SCALE = 24", "SCALE = 23", 1))
        mout = os.path.join(td, "mut.raw")
        subprocess.run([sys.executable, mut, "raw", ROMZIP, log, mout], check=True)
        m = open(mout, "rb").read()
        nd = sum(1 for i in range(0, min(len(w), len(m)), 2) if w[i:i + 2] != m[i:i + 2])
        check(nd > 1000000, f"a reference with SCALE = 23 differs in {nd} samples (need > 1,000,000)")
    r = subprocess.run([os.path.join(REPO, "cart", "build", "cart_sim"), ROMZIP, "3000"], cwd=os.path.join(REPO, "cart"),
                       capture_output=True, text=True, timeout=900)
    check(r.returncode == 0 and "ok:" in r.stdout, "cart_sim runs 3000 Vectrex frames: " + (r.stdout.strip().splitlines() or ["(nothing)"])[-1])
    r = subprocess.run([os.path.join(REPO, "cart", "build", "cart_sim_jack"), ROMZIP, "3000"], cwd=os.path.join(REPO, "cart"),
                       capture_output=True, text=True, timeout=900)
    mm = re.search(r"jack samples (\d+) arcade frames (\d+)", r.stdout)
    check(r.returncode == 0 and "ok:" in r.stdout and mm and int(mm.group(1)) == 528 * int(mm.group(2)) and int(mm.group(2)) > 3000,
          "cart_sim_jack runs 3000 Vectrex frames with 528 jack samples per arcade frame: "
          + (mm.group(0) if mm else "(no jack samples line)"))
    main_src = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    depth, outside, inside = 0, "", ""
    for line in main_src.splitlines():
        t = line.strip()
        if t.startswith("#if"):
            depth += 1 if depth or "SOUND_JACK" in t else 0
        if depth:
            inside += line + "\n"
        else:
            outside += line + "\n"
        if t.startswith("#endif") and depth:
            depth -= 1
    names = ("wsg_init", "wsg_frame", "jack_push", "jack_pump")
    check(all(k in inside for k in names) and not any(k in outside for k in names),
          "main.c calls wsg_init, wsg_frame, jack_push and jack_pump, only inside SOUND_JACK blocks")


def task24():
    """JACK part 2: the 54xx noise in C == tools/noise54.py (alone and mixed with the WSG); wired behind SOUND_JACK."""
    import zipfile
    ref = os.path.join(REPO, "tools", "noise54.py")
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/noise54.py", "tools/wsg.py"], cwd=REPO)
    check(r.returncode == 0, "the references tools/noise54.py and tools/wsg.py are unchanged")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/noise_replay", "build/cart_sim", "build/cart_sim_jack"],
                       capture_output=True, text=True)
    if not check(r.returncode == 0, "make builds build/noise_replay, build/cart_sim and build/cart_sim_jack"):
        print(r.stdout[-1500:], r.stderr[-1500:])
        return
    src_path = os.path.join(REPO, "cart", "src", "noise54.c")
    src = open(src_path).read() if os.path.exists(src_path) else ""
    check(src and not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/noise54.c exists and uses no stdio, heap or floating point")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-Icart/src", "-c", "cart/src/noise54.c", "-o", os.devnull],
                           cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "noise54.c compiles for the cart" + ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    log = os.path.join(REPO, "prototype", "out", "sound", "session2.txt")
    replay = os.path.join(REPO, "cart", "build", "noise_replay")
    def same(want, got, what):
        w = open(want, "rb").read()
        g = open(got, "rb").read() if os.path.exists(got) else b""
        first = next((i // 2 for i in range(0, min(len(w), len(g)), 2) if w[i:i + 2] != g[i:i + 2]), None)
        if first is None and len(w) != len(g):
            first = min(len(w), len(g)) // 2
        check(w == g and len(w) // 2 == 8164464,
              f"{what} ({len(g) // 2} of {len(w) // 2} samples"
              + ("" if first is None else f"; first difference at sample {first}, frame {first // 528}") + ")")
        return w
    with tempfile.TemporaryDirectory() as td:
        prom = os.path.join(td, "bos1-1.1d")
        open(prom, "wb").write(zipfile.ZipFile(ROMZIP).read("bos1-1.1d"))
        want, got = os.path.join(td, "want.raw"), os.path.join(td, "got.raw")
        subprocess.run([sys.executable, ref, "raw", log, want], check=True)
        subprocess.run([replay, "raw", log, got], capture_output=True, timeout=600)
        w = same(want, got, "noise_replay raw equals noise54.py raw")
        wantm, gotm = os.path.join(td, "wantm.raw"), os.path.join(td, "gotm.raw")
        subprocess.run([sys.executable, ref, "mix", ROMZIP, log, wantm], check=True)
        subprocess.run([replay, "mix", prom, log, gotm], capture_output=True, timeout=600)
        same(wantm, gotm, "noise_replay mix equals noise54.py mix")
        mut = os.path.join(td, "noise54.py")
        # the shot (burst C) is SHOT_* since the 2026-11-27 refit: perturb its first gain
        open(mut, "w").write(open(ref).read().replace("SHOT_G = [13964,", "SHOT_G = [13965,", 1))
        mout = os.path.join(td, "mut.raw")
        subprocess.run([sys.executable, mut, "raw", log, mout], check=True)
        m = open(mout, "rb").read()
        nd = sum(1 for i in range(0, min(len(w), len(m)), 2) if w[i:i + 2] != m[i:i + 2])
        check(nd > 100000, f"a reference with SHOT_G[0] + 1 differs in {nd} samples (need > 100,000)")
    for exe in ("cart_sim", "cart_sim_jack"):
        r = subprocess.run([os.path.join(REPO, "cart", "build", exe), ROMZIP, "3000"], cwd=os.path.join(REPO, "cart"),
                           capture_output=True, text=True, timeout=900)
        mm = re.search(r"jack samples (\d+) arcade frames (\d+)", r.stdout)
        ok = r.returncode == 0 and "ok:" in r.stdout
        if exe == "cart_sim_jack":
            ok = ok and mm and int(mm.group(1)) == 528 * int(mm.group(2)) and int(mm.group(2)) > 3000
        check(ok, f"{exe} runs 3000 Vectrex frames: " + (r.stdout.strip().splitlines() or ["(nothing)"])[-1]
              + (" / " + mm.group(0) if mm else ""))
    main_src = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    depth, outside, inside = 0, "", ""
    for line in main_src.splitlines():
        t = line.strip()
        if t.startswith("#if"):
            depth += 1 if depth or "SOUND_JACK" in t else 0
        if depth:
            inside += line + "\n"
        else:
            outside += line + "\n"
        if t.startswith("#endif") and depth:
            depth -= 1
    names = ("noise54_init", "noise54_frame")   # noise54_mix moved into sound_jack.c's final mix with Task 25
    check(all(k in inside for k in names) and not any(k in outside for k in names),
          "main.c calls noise54_init and noise54_frame, only inside SOUND_JACK blocks")
    i = main_src.find("noise54_frame(")
    j = main_src.find("sound_frame();", i) if i >= 0 else -1
    k = main_src.rfind("sound_frame();", 0, i) if i >= 0 else -1
    loop = main_src.find("machine_frame_end()")
    check(i >= 0 and j > i and (k < loop), "noise54_frame runs before the sound_frame() call that clears mach.noise_n")


def task25():
    """JACK part 3: the 52xx speech in C == tools/speech52.py (alone and in the final mix); captured; wired."""
    import zipfile
    ref = os.path.join(REPO, "tools", "speech52.py")
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/speech52.py", "tools/noise54.py", "tools/wsg.py"], cwd=REPO)
    check(r.returncode == 0, "the references tools/speech52.py, noise54.py and wsg.py are unchanged")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/speech_replay", "build/host_run", "build/cart_sim",
                        "build/cart_sim_jack"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make builds build/speech_replay, build/host_run, build/cart_sim and build/cart_sim_jack"):
        print(r.stdout[-1500:], r.stderr[-1500:])
        return
    src_path = os.path.join(REPO, "cart", "src", "speech52.c")
    src = open(src_path).read() if os.path.exists(src_path) else ""
    check(src and not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/speech52.c exists and uses no stdio, heap or floating point")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-Icart/src", "-c", "cart/src/speech52.c", "-o", os.devnull],
                           cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "speech52.c compiles for the cart" + ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    log = os.path.join(REPO, "prototype", "out", "sound", "session2.txt")
    replay = os.path.join(REPO, "cart", "build", "speech_replay")
    def same(want, got, what):
        w = open(want, "rb").read()
        g = open(got, "rb").read() if os.path.exists(got) else b""
        first = next((i // 2 for i in range(0, min(len(w), len(g)), 2) if w[i:i + 2] != g[i:i + 2]), None)
        if first is None and len(w) != len(g):
            first = min(len(w), len(g)) // 2
        check(w == g and len(w) // 2 == 8164464,
              f"{what} ({len(g) // 2} of {len(w) // 2} samples"
              + ("" if first is None else f"; first difference at sample {first}, frame {first // 528}") + ")")
        return w
    with tempfile.TemporaryDirectory() as td:
        z = zipfile.ZipFile(ROMZIP)
        prom, rom = os.path.join(td, "bos1-1.1d"), os.path.join(td, "speech.bin")
        open(prom, "wb").write(z.read("bos1-1.1d"))
        open(rom, "wb").write(b"".join(z.read(n) for n in ("bos1_9.5n", "bos1_10.5m", "bos1_11.5k")))
        want, got = os.path.join(td, "want.raw"), os.path.join(td, "got.raw")
        subprocess.run([sys.executable, ref, "raw", ROMZIP, log, want], check=True)
        subprocess.run([replay, "raw", rom, log, got], capture_output=True, timeout=600)
        w = same(want, got, "speech_replay raw equals speech52.py raw")
        wantm, gotm = os.path.join(td, "wantm.raw"), os.path.join(td, "gotm.raw")
        subprocess.run([sys.executable, ref, "mix", ROMZIP, log, wantm], check=True)
        subprocess.run([replay, "mix", prom, rom, log, gotm], capture_output=True, timeout=600)
        same(wantm, gotm, "speech_replay mix equals speech52.py mix")
        mut = os.path.join(td, "speech52.py")
        src_ref = open(ref).read()
        gm = re.search(r"\nGAIN = (\d+)", src_ref)
        open(mut, "w").write(src_ref.replace(gm.group(0), "\nGAIN = %d" % (int(gm.group(1)) + 1), 1) if gm else src_ref)
        mout = os.path.join(td, "mut.raw")
        subprocess.run([sys.executable, mut, "raw", ROMZIP, log, mout], check=True)
        m = open(mout, "rb").read()
        nd = sum(1 for i in range(0, min(len(w), len(m)), 2) if w[i:i + 2] != m[i:i + 2])
        check(nd > 100000, f"a reference with GAIN + 1 differs in {nd} samples (need > 100,000)")
        sp = os.path.join(td, "speech.txt")
        iodir = os.path.join(IO, "session2-a")
        frames = sum(1 for l in open(os.path.join(iodir, "ports.txt")) if not l.startswith("#")) - 1
        host_run(iodir, frames, {"HOST_SPEECH": sp})
        rows = [l.split() for l in open(sp)] if os.path.exists(sp) else []
        vals = [int(p[2], 16) for p in rows if len(p) == 3 and p[0] == "S"]
        nz = [v for v in vals if v]
        check(len(nz) >= 10 and all(1 <= v <= 5 for v in nz) and len(vals) == len(rows),
              f"HOST_SPEECH: {len(nz)} non-zero speech commands (need >= 10), values {sorted(set(nz))} (need 1-5)")
    for exe in ("cart_sim", "cart_sim_jack"):
        r = subprocess.run([os.path.join(REPO, "cart", "build", exe), ROMZIP, "3000"], cwd=os.path.join(REPO, "cart"),
                           capture_output=True, text=True, timeout=900)
        mm = re.search(r"jack samples (\d+) arcade frames (\d+)", r.stdout)
        ok = r.returncode == 0 and "ok:" in r.stdout
        if exe == "cart_sim_jack":
            ok = ok and mm and int(mm.group(1)) == 528 * int(mm.group(2)) and int(mm.group(2)) > 3000
        check(ok, f"{exe} runs 3000 Vectrex frames: " + (r.stdout.strip().splitlines() or ["(nothing)"])[-1]
              + (" / " + mm.group(0) if mm else ""))
    main_src = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    depth, outside, inside = 0, "", ""
    for line in main_src.splitlines():
        t = line.strip()
        if t.startswith("#if"):
            depth += 1 if depth or "SOUND_JACK" in t else 0
        if depth:
            inside += line + "\n"
        else:
            outside += line + "\n"
        if t.startswith("#endif") and depth:
            depth -= 1
    names = ("speech52_init", "speech52_frame", "jack_mix3")
    check(all(k in inside for k in names) and not any(k in outside for k in names) and "noise54_mix" not in main_src,
          "main.c calls speech52_init, speech52_frame and jack_mix3 only inside SOUND_JACK blocks, and not noise54_mix")
    i = main_src.find("speech52_frame(")
    j = main_src.find("sound_frame();", i) if i >= 0 else -1
    k = main_src.rfind("sound_frame();", 0, i) if i >= 0 else -1
    loop = main_src.find("machine_frame_end()")
    check(i >= 0 and j > i and k < loop, "speech52_frame runs before the sound_frame() call")
    check("speech_n = 0" in main_src.replace("mach.speech_n = 0", "speech_n = 0"), "sound_frame() clears mach.speech_n")


def task13():
    """P1-3 + P1-6 (revised 2026-11-26, docs/plan-phase1.md): the machine boots like MAME, never stalls, and a
    scripted coin + start plays a game in which the player scores."""
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/host_run"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/host_run builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    if os.path.exists(ARM_GCC):
        kit = os.path.join(KIT, "third_party/aae")
        for src in ("machine", "cpus", "customs"):
            r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                                "-std=gnu11", "-Wall", "-Werror", "-DMZ80_IDLE_SKIP", "-Icart/src", "-I" + kit,
                                "-c", f"cart/src/{src}.c", "-o", os.devnull], cwd=REPO, capture_output=True, text=True)
            check(r.returncode == 0, f"{src}.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
                  ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    with tempfile.TemporaryDirectory() as td:
        for run in RUNS:
            iodir = os.path.join(IO, f"{run}-a")
            frames = sum(1 for l in open(os.path.join(iodir, "ports.txt")) if not l.startswith("#")) - 1
            # 1. boot: no difference that lasts 3 frames or more before frame 846
            dump = os.path.join(td, f"{run}.bin")
            host_run(iodir, 900, {"HOST_DUMP": dump})
            r = subprocess.run([sys.executable, os.path.join(REPO, "cart", "tools", "cmp_ram.py"), dump,
                                os.path.join(iodir, "ram.bin"), "3"], capture_output=True, text=True)
            m = re.search(r"first persistent (\d+|None)", r.stdout)
            first = None if not m or m.group(1) == "None" else int(m.group(1))
            check(m is not None and (first is None or first >= 846),
                  f"{run}: shared RAM equals MAME's through boot (first persistent difference at frame {first}, need >= 846)")
            # 2. no stall over the whole recording
            st = os.path.join(td, f"{run}.stats")
            r = host_run(iodir, frames, {"HOST_STATS": st})
            stats = read_stats(st) if os.path.exists(st) else []
            gaps = stall_report(stats)
            check(len(stats) == frames and gaps[0] == 0 and gaps[1] <= 20 and gaps[2] <= 1000,
                  f"{run}: {len(stats)} of {frames} frames; longest gap from frame 860: main IRQ {gaps[0]} (need 0), "
                  f"sub IRQ {gaps[1]} (need <= 20; MAME's own is 17 at frame 986), sub 06xx NMI {gaps[2]} (need <= 1000)")
        # seen to fail: without the interrupt-acceptance cycles the attract run stalls at frame 986
        st = os.path.join(td, "neg.stats")
        host_run(os.path.join(IO, "attract-a"), 3000, {"HOST_STATS": st, "IRQCYC": "0", "NMICYC": "0"})
        gaps = stall_report(read_stats(st)) if os.path.exists(st) else [0, 0, 0]
        check(gaps[0] > 0, f"the stall check catches the known frame-986 stall (IRQCYC=0 NMICYC=0: main IRQ gap {gaps[0]})")
        # 3. a scripted game: coin, start, the game starts and the player scores
        play = os.path.join(td, "play")
        os.makedirs(play)
        frames = 7000
        play_script(os.path.join(play, "ports.txt"), frames)
        st = os.path.join(play, "stats.txt")
        host_run(play, frames, {"HOST_STATS": st, "HOST_IOLOG": os.path.join(play, "io.txt"), "HOST_IOLOG_NOPOLL": "1"})
        gaps = stall_report(read_stats(st)) if os.path.exists(st) else [9999] * 3
        check(gaps[0] == 0 and gaps[1] <= 20, f"scripted game: no stall (main IRQ gap {gaps[0]}, sub IRQ gap {gaps[1]})")
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "chip_streams.py"), play], check=True, capture_output=True)
        started = scored = None
        frame = 0
        for line in open(os.path.join(play, "chips", "50xx_1.txt")):
            p = line.split()
            if p[0] == "F":
                frame = int(p[1])
            elif p[0] == "T" and frame >= 1400:
                if started is None and p[2] == "W" and p[3:6] == ["10", "60", "70"]:
                    started = frame
                if scored is None and started is not None and p[2] == "R" and any(int(b, 16) for b in p[3:]):
                    scored = frame
        check(started is not None and started <= 1430,
              f"scripted game: the game starts after coin + start (50xx new-game reset at frame {started}, start pressed at 1400)")
        check(scored is not None, f"scripted game: the player scores (first non-zero score read back at frame {scored})")
        # seen to fail: the same script without the coin must not start a game
        nocoin = os.path.join(td, "nocoin")
        os.makedirs(nocoin)
        play_script(os.path.join(nocoin, "ports.txt"), 2000, coin=None)
        host_run(nocoin, 2000, {"HOST_IOLOG": os.path.join(nocoin, "io.txt"), "HOST_IOLOG_NOPOLL": "1"})
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "chip_streams.py"), nocoin], check=True, capture_output=True)
        txt = open(os.path.join(nocoin, "chips", "50xx_1.txt")).read()
        check("W 10 60 70" not in txt, "without a coin the same script starts no game (the start check can fail)")


def task26():
    """P1-9: horizontal-facing stations in the C renderer == tools/vector_frame.py (attract demo + session 2)."""
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/vector_frame.py", "tools/art_sheet.py",
                        "prototype/art/designs.json"], cwd=REPO)
    check(r.returncode == 0, "the reference tools/vector_frame.py (and art_sheet.py, designs.json) is unchanged")
    att = os.path.join(REPO, "prototype", "out", "attract1")
    s2 = os.path.join(REPO, "prototype", "out", "session2")
    for d, sheet in ((att, "1"), (s2, "2")):
        if not os.path.exists(os.path.join(d, "vector", "frames.txt")):
            subprocess.run([sys.executable, os.path.join(REPO, "tools", "vector_frame.py"), d, "--export", "--sheet", sheet],
                           check=True, capture_output=True)
    hdr = os.path.join(REPO, "cart", "src", "art_tables.h")
    before = open(hdr).read() if os.path.exists(hdr) else None
    r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "art_to_c.py")], cwd=REPO, capture_output=True, text=True)
    check(r.returncode == 0 and before is not None and open(hdr).read() == before,
          "tools/art_to_c.py regenerates cart/src/art_tables.h identically (committed header is current)")
    hsrc = open(hdr).read() if os.path.exists(hdr) else ""
    check(re.search(r"art_stations_h\s*\[\s*64\s*\*\s*4\s*\]", hsrc) is not None, "art_tables.h has art_stations_h[64 * 4]")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/render_replay", "build/cart_sim"],
                       capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/render_replay build/cart_sim builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    src = open(os.path.join(REPO, "cart", "src", "render.c")).read()
    check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/render.c uses no stdio, heap or floating point")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/render.c", "-o", os.devnull, "-Icart/src"],
                           cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "render.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
              ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    # which attract frames draw a horizontal station (the reference's own find_stations + on-field test)
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import vector_frame as VF
    hframes, cur, regs = set(), None, None
    for line in open(os.path.join(att, "vector", "frames.txt")):
        if line.startswith("F "):
            cur = int(line.split()[1])
        elif line.startswith("V "):
            vram = bytes.fromhex(line.split()[1])
        elif line.startswith("R "):
            sx, sy = map(int, line.split()[1:3])
            for r0, c0, door, core, facing in VF.find_stations(vram):
                if facing == "horizontal":
                    hframes.add(cur)
                    break
    with tempfile.TemporaryDirectory() as td:
        for name, d in (("session 2", s2), ("attract demo", att)):
            want = read_strokes(os.path.join(d, "vector", "strokes.txt"))
            out = os.path.join(td, "got.txt")
            r = subprocess.run([os.path.join(REPO, "cart", "build", "render_replay"), os.path.join(d, "vector", "frames.txt"), out],
                               capture_output=True, text=True, timeout=900)
            got = read_strokes(out) if r.returncode == 0 and os.path.exists(out) else {}
            exact, bad = compare_strokes(want, got)
            nw = sum(len(v) for v in want.values()); ng = sum(len(v) for v in got.values())
            if not check(exact >= int(0.999 * len(want)) and abs(ng - nw) <= nw // 2000,
                         f"{name}: {exact} of {len(want)} frames stroke-for-stroke equal (need 99.9 %); strokes {ng} vs {nw}"):
                print("  first differing frames:", bad[:10])
            if name == "attract demo":
                hb = [f for f in bad if f in hframes]
                check(len(hframes) >= 450 and len(hb) <= len(hframes) // 100,
                      f"attract demo: {len(hframes) - len(hb)} of {len(hframes)} frames with a horizontal station equal (need 99 %)")
        # Horizontal door stages (2026-11-27): no capture has a horizontal station opening, so write each door tile
        # (VF.H_DOOR_TILES) into the horizontal cores of the attract frames, frame k getting the k-th code in turn,
        # and compare the C renderer with the reference on those.
        Dn = {o["name"]: o for o in json.load(open(os.path.join(REPO, "prototype", "art", "designs.json")))["objects"]}
        codes = sorted(VF.H_DOOR_TILES)
        fx_path, sx_path = os.path.join(td, "hdoor_frames.txt"), os.path.join(td, "hdoor_strokes.txt")
        nsyn, nstage, k = 0, {}, 0
        with open(fx_path, "w") as fx, open(sx_path, "w") as sx:
            frame = None
            for line in list(open(os.path.join(att, "vector", "frames.txt"))) + ["F -1"]:
                t = line.split()
                if t[0] == "F":
                    if frame is not None and frame["frame"] in hframes:
                        v = bytearray(frame["vram"])
                        code = codes[k % len(codes)]
                        hit = False
                        for i in range(1024):
                            if v[0x400 + i] == 243:
                                v[0x400 + i] = code
                                hit = True
                        if hit:
                            k += 1
                            d = {"vram": bytes(v).hex(), "regs": frame["regs"], "sprites": frame["sprites"],
                                 "bullets": frame["bullets"]}
                            VF.export_frame(fx, sx, frame["frame"], d, VF.scene(d, Dn))
                            nsyn += 1
                            for st in VF.find_stations(bytes(v)):
                                if st[-1] == "horizontal" and st[3]:
                                    nstage[st[2]] = nstage.get(st[2], 0) + 1
                    frame = {"frame": int(t[1]), "sprites": [], "bullets": []} if int(t[1]) >= 0 else None
                elif t[0] == "V":
                    frame["vram"] = bytes.fromhex(t[1])
                elif t[0] == "R":
                    frame["regs"] = {"scrollx": int(t[1]), "scrolly": int(t[2])}
                elif t[0] == "P":
                    frame["sprites"].append(dict(zip(("code", "x", "y", "flipx", "flipy", "color"), map(int, t[1:7]))))
                elif t[0] == "B":
                    frame["bullets"].append({"x": int(t[1]), "y": int(t[2])})
        check(nsyn >= 400 and all(nstage.get(s, 0) >= 50 for s in range(4)),
              f"{nsyn} attract frames rewritten with horizontal door tiles; stages seen {dict(sorted(nstage.items()))} (need 50 each)")
        want = read_strokes(sx_path)
        out = os.path.join(td, "hdoor_got.txt")
        r = subprocess.run([os.path.join(REPO, "cart", "build", "render_replay"), fx_path, out],
                           capture_output=True, text=True, timeout=900)
        got = read_strokes(out) if r.returncode == 0 and os.path.exists(out) else {}
        exact, bad = compare_strokes(want, got)
        if not check(len(want) >= 400 and exact == len(want),
                     f"horizontal door stages: {exact} of {len(want)} rewritten frames stroke-for-stroke equal (need all)"):
            print("  first differing frames:", bad[:10])
    r = subprocess.run([os.path.join(REPO, "cart", "build", "cart_sim"), ROMZIP, "3000"], cwd=os.path.join(REPO, "cart"),
                       capture_output=True, text=True, timeout=900)
    check(r.returncode == 0 and "ok:" in r.stdout, "cart_sim runs 3000 Vectrex frames: " + (r.stdout.strip().splitlines() or ["(nothing)"])[-1])
    # the cart image must link: the host build has no RAM limit (2026-11-26: 4096-entry station lists overflowed it by 14.7 KB)
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "uvm2"], capture_output=True, text=True, timeout=1800)
    check(r.returncode == 0 and "Build OK" in r.stdout, "make -C cart uvm2 links the cart image (fits in RAM)" +
          ("" if r.returncode == 0 else ": " + " ".join(l for l in (r.stdout + r.stderr).splitlines() if "overflow" in l or "will not fit" in l)[:300]))


VEX_VERSION = re.search(r'#define VEX_VERSION "([^"]+)"', open(os.path.join(REPO, "cart", "src", "version.h")).read()).group(1)
CREDITS_PAGES = [
    ["VEXONIAN", "A VECTORIZED BOSCONIAN", "FOR THE UVMC2", "VERSION " + VEX_VERSION],
    ["CONTROLS", "1 - FIRE", "2 - PAUSE", "3 - COIN", "4 - START"],
    ["JOHN EMMER", "OPUS 5.5", "DEEPSEEK 4.1 FLASH 1017", "GITHUB.COM/EMMULATOR/VEXONIAN"],
    ["UVMC2 SDK AND KIT", "BY DANI FERRER", "GITHUB.COM/TULLULAH"],
    ["KICK START FROM", "CRAZY CLIMBER UVMC2", "BY NIGEL CARL HARRISON"],
    ["MULTI-Z80 CPU EMULATOR BY", "NEIL BRADLEY", "(NEIL@SYNTHCOM.COM)"],
    ["FATFS BY CHAN", "PUFF BY MARK ADLER", "AAE AND PICO SDK CODE"],
    ["BOSCONIAN (C) 1981 NAMCO", "PLAYS YOUR OWN ROMSET"],
]

CREDITS_HARNESS = r"""
#include <stdio.h>
#include <stdint.h>
#include "credits.h"
static long n, n127, bad_b, minx, maxx, miny, maxy; static uint64_t h;
static void out(int32_t x0, int32_t y0, int32_t x1, int32_t y1, uint8_t b, void *u)
{
    int32_t v[4] = { x0, y0, x1, y1 }; int i;
    (void)u;
    n++;
    n127 += b == 127;
    bad_b += b != 100 && b != 127;
    for (i = 0; i < 4; i++) h = (h ^ (uint64_t)(uint32_t)v[i]) * 1099511628211ull;
    h = (h ^ b) * 1099511628211ull;
    minx = x0 < minx ? x0 : minx;
    minx = x1 < minx ? x1 : minx;
    maxx = x0 > maxx ? x0 : maxx;
    maxx = x1 > maxx ? x1 : maxx;
    miny = y0 < miny ? y0 : miny;
    miny = y1 < miny ? y1 : miny;
    maxy = y0 > maxy ? y0 : maxy;
    maxy = y1 > maxy ? y1 : maxy;
}
int main(void)
{
    int p, l, t, pages = credits_page_count();
    printf("PAGES %d %d\n", pages, CREDITS_PAGE_FRAMES);
    for (p = 0; p < pages; p++)
        for (l = 0; l < 32 && credits_line(p, l); l++)
            printf("L %d %s\n", p, credits_line(p, l));
    for (t = 0; t < 2 * pages * CREDITS_PAGE_FRAMES; t++) {
        int r;
        n = n127 = bad_b = 0; h = 1469598103934665603ull;
        minx = miny = 1 << 30; maxx = maxy = -(1 << 30);
        r = credits_frame(t, out, 0);
        printf("F %d %d %ld %ld %ld %ld %ld %ld %ld %llx\n", t, r, n, n127, bad_b, minx, maxx, miny, maxy,
               (unsigned long long)h);
    }
    return 0;
}
"""


def task28():
    """P1-10: our title and credits pages before the game (cart/src/credits.c)."""
    src_c, src_h = os.path.join(REPO, "cart", "src", "credits.c"), os.path.join(REPO, "cart", "src", "credits.h")
    if not check(os.path.exists(src_c) and os.path.exists(src_h), "cart/src/credits.c and credits.h exist"):
        return
    src = open(src_c).read()
    check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/credits.c uses no stdio, heap or floating point")
    kit_sdk = os.path.join(KIT, "sdk/uvm2-sdk")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/credits.c", "-o", os.devnull, "-Icart/src",
                            "-I" + kit_sdk], cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "credits.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
              ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    with tempfile.TemporaryDirectory() as td:
        hc, exe = os.path.join(td, "h.c"), os.path.join(td, "h")
        open(hc, "w").write(CREDITS_HARNESS)
        r = subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-I" + os.path.join(REPO, "cart", "src"),
                            "-I" + kit_sdk, hc, src_c, "-o", exe], capture_output=True, text=True)
        if not check(r.returncode == 0, "the gate's harness builds against credits.c (host cc -Wall -Werror)" +
                     ("" if r.returncode == 0 else ": " + r.stderr.strip()[:400])):
            return
        r = subprocess.run([exe], capture_output=True, text=True, timeout=120)
        if not check(r.returncode == 0, "the harness runs"):
            return
    lines = r.stdout.splitlines()
    pages, period = map(int, lines[0].split()[1:3])
    check(pages == 8 and period == 250, f"credits_page_count() == 8 and CREDITS_PAGE_FRAMES == 250 (got {pages}, {period})")
    got = [[] for _ in range(pages)]
    for ln in lines:
        if ln.startswith("L "):
            _, p, text = ln.split(" ", 2)
            got[int(p)].append(text)
    check(got == CREDITS_PAGES, "the pages' text is exactly the spec's" +
          ("" if got == CREDITS_PAGES else f": first difference on page "
           f"{next(i for i in range(max(len(got), 8)) if i >= len(got) or i >= 8 or got[i] != CREDITS_PAGES[i])}"))
    frames = [ln.split() for ln in lines if ln.startswith("F ")]
    F = [(int(f[1]), int(f[2]), int(f[3]), int(f[4]), int(f[5]), int(f[6]), int(f[7]), int(f[8]), int(f[9]), f[10])
         for f in frames]
    check(len(F) == 2 * 8 * period, f"two full cycles drawn ({len(F)} frames)")
    bad_n = [t for t, r_, n, *_ in F if not (10 <= n <= 400) or r_ != n]
    check(not bad_n, f"every frame draws 10-400 strokes and returns its count ({len(bad_n)} frames don't; first {bad_n[:3]})")
    bad_box = [t for t, r_, n, n127, bb, x0, x1, y0, y1, h in F
               if x0 < 8 * 16 or x1 > 216 * 16 or y0 < 8 * 16 or y1 > 272 * 16]
    check(not bad_box, f"every endpoint inside 8-216 px across and 8-272 down ({len(bad_box)} frames outside; first {bad_box[:3]})")
    check(all(bb == 0 for *_, bb, x0, x1, y0, y1, h in [(f[4], f[5], f[6], f[7], f[8], f[9]) for f in F]),
          "brightnesses only 100 or 127")
    by_page = {}
    for f in F:
        by_page.setdefault((f[0] // period) % 8, set()).add((f[2], f[3], f[5], f[6], f[7], f[8], f[9]))
    check(all(len(v) == 1 for v in by_page.values()) and len(by_page) == 8, "each page is static (the same strokes all its frames)")
    hashes = [next(iter(by_page[p]))[-1] for p in range(8)] if len(by_page) == 8 else []
    check(hashes and all(hashes[p] != hashes[(p + 1) % 8] for p in range(8)), "each page differs from the one before it")
    for p in range(8):
        if p not in by_page:
            continue
        n, n127, x0, x1, y0, y1, h = next(iter(by_page[p]))
        cx, cy = (x0 + x1) / 32, (y0 + y1) / 32
        check(abs(cx - 112) <= 4 and 250 * 16 <= y1 <= 272 * 16,
              f"page {p} centred across (x {cx:.1f} of 112 +- 4) with the footer at its foot (bottom {y1 / 16:.0f} px of 250-272)")
        if p == 0:
            check((y1 - y0) / 16 >= 90 and n127 >= 20, f"page 0 has the big title (height {(y1 - y0) / 16:.0f} px of >= 90, "
                  f"{n127} strokes at 127 of >= 20)")
        else:
            check(n127 == 0, f"page {p} uses no brightness 127")
    main_c = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    blocks = re.findall(r"#ifndef NO_PI(.*?)#(?:endif|else)", main_c, re.S)
    check('#include "credits.h"' in main_c and any("credits_frame(" in b for b in blocks),
          'cart/src/main.c includes credits.h and calls credits_frame( inside an #ifndef NO_PI block')
    mk = open(os.path.join(REPO, "cart", "Makefile")).read()
    m = re.search(r"^UVM2_SRCS\s*=.*$", mk, re.M)
    check(m is not None and "src/credits.c" in m.group(0), "src/credits.c is in UVM2_SRCS")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "uvm2", "JACK=1"], capture_output=True, text=True, timeout=1800)
    check(r.returncode == 0 and "Build OK" in r.stdout, "make -C cart uvm2 JACK=1 links the jack image")
    print("-- gate 26 (regression: renderer, cart_sim, the cart image) --")
    task26()


def _hs_file(entries, bad_sum=False):
    """the Task 29 file: VXHI, 5 x (3 name tile codes, 3 BCD score bytes), 16-bit sum of bytes 0-33 (low first)"""
    def code(ch):
        return ord(ch) - 48 if ch.isdigit() else ord(ch) - 55
    b = bytearray(b"VXHI")
    for name, score in entries:
        b += bytes(code(c) for c in name)
        d = "%06d" % score
        b += bytes(int(d[i:i + 2], 16) for i in (0, 2, 4))
    s = sum(b) & 0xFFFF
    if bad_sum:
        s ^= 0x5555
    return bytes(b + bytes([s & 0xFF, s >> 8]))


def _hs_screens(dump):
    """(frame, HI-SCORE text, BEST 5 rows or None) for every SIM_VDUMP frame"""
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import hud as H
    vis = H.visible_colours()
    out = []
    for f in H.read_frames(dump):
        v = f["vram"]
        hi = "".join((H.tile_char(c) or " ") if vis[col] else " " for c, col in (H.panel(v, 3, k) for k in range(8))).strip()
        rows = []
        for r in range(32):
            t = ""
            for c in range(32):
                i = r * 32 + c
                code, col = v[0x400 + i], v[0xC00 + i] & 0x3F
                t += (H.tile_char(code) or ("." if code == 0x34 else " ")) if vis[col] else " "
            rows.append(" ".join(t.split()))
        best = [r for r in rows if r[:3] in ("1ST", "2ND", "3RD", "4TH", "5TH")]
        out.append((f["frame"], hi, best if len(best) == 5 else None))
    return out


def task29():
    """P1-11: the high-score table kept on the SD card (cart/src/hiscore.c)."""
    src_c = os.path.join(REPO, "cart", "src", "hiscore.c")
    if not check(os.path.exists(src_c) and os.path.exists(os.path.join(REPO, "cart", "src", "hiscore.h")),
                 "cart/src/hiscore.c and hiscore.h exist"):
        return
    src = open(src_c).read()
    check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/hiscore.c uses no stdio, heap or floating point")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/hiscore.c", "-o", os.devnull, "-Icart/src"],
                           cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "hiscore.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
              ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/cart_sim"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/cart_sim builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    sim = os.path.join(REPO, "cart", "build", "cart_sim")
    table = [("VEX", 50000), ("ABC", 40000), ("DEF", 30000), ("GHI", 25000), ("JKL", 21000)]
    want_rows = ["1ST 50000 VEX", "2ND 40000 ABC", "3RD 30000 DEF", "4TH 25000 GHI", "5TH 21000 JKL"]

    def run(sd, frames, extra=None):
        env = dict(os.environ)
        env.pop("SIM_POKE", None); env.pop("SIM_POKE_AT", None)
        env["SIM_SD_DIR"] = sd
        env["SIM_VDUMP"] = os.path.join(sd, "..", os.path.basename(sd) + ".vdump")
        if os.path.exists(env["SIM_VDUMP"]):
            os.remove(env["SIM_VDUMP"])
        env.update(extra or {})
        r = subprocess.run([sim, ROMZIP, str(frames)], cwd=os.path.join(REPO, "cart"), env=env,
                           capture_output=True, text=True, timeout=1800)
        ok = r.returncode == 0 and "ok:" in r.stdout and os.path.exists(env["SIM_VDUMP"])
        return ok, (_hs_screens(env["SIM_VDUMP"]) if ok else [])

    with tempfile.TemporaryDirectory() as td:
        def sdir(name, content=None):
            d = os.path.join(td, name)
            os.makedirs(os.path.join(d, ".conf"))
            if content is not None:
                open(os.path.join(d, ".conf", "VEXONIAN.HI"), "wb").write(content)
            return d
        good = _hs_file(table)
        # restore
        d = sdir("restore", good)
        ok, scr = run(d, 5000)
        if check(ok, "cart_sim runs 5000 frames with SIM_SD_DIR and SIM_VDUMP"):
            tabs = [b for f, h, b in scr if b]
            check(tabs and all(b == want_rows for b in tabs),
                  "restore: the BEST 5 screen shows the file's five entries" + ("" if tabs else " (no BEST 5 screen dumped)") +
                  ("" if not tabs or tabs[0] == want_rows else f": got {tabs[0]}"))
            his = [(f, h) for f, h, b in scr if f >= 1200]
            badh = [x for x in his if x[1] != "50000"]
            check(his and not badh, f"restore: HI-SCORE 50000 in every dump from frame 1200 ({len(badh)} of {len(his)} differ; first {badh[:2]})")
            check(open(os.path.join(d, ".conf", "VEXONIAN.HI"), "rb").read() == good, "no needless change: the file is byte-identical")
        # save
        d = sdir("save", good)
        ok, scr = run(d, 3000, {"SIM_POKE_AT": "2000", "SIM_POKE": "8bc8:1d1e1f,8be8:00045000"})
        if check(ok, "cart_sim runs the save case"):
            want = _hs_file([("VEX", 50000), ("TUV", 45000), ("DEF", 30000), ("GHI", 25000), ("JKL", 21000)])
            got = open(os.path.join(d, ".conf", "VEXONIAN.HI"), "rb").read()
            check(got == want, "save: the file holds VEX 50000, TUV 45000, DEF 30000, GHI 25000, JKL 21000" +
                  ("" if got == want else f" (got {got.hex()})"))
        # the score chip gets the restored 1ST too: a game that beats it moves HI-SCORE (console 2026-11-30: the
        # chip kept the ROM's 20000, so HI-SCORE followed the player from 20000 on and no longer matched 1ST)
        d = sdir("chip", _hs_file([("VEX", 500), ("ABC", 400), ("DEF", 300), ("GHI", 200), ("JKL", 100)]))
        script = os.path.join(td, "chip.script")
        with open(script, "w") as f:
            f.write("1500 4 0 0\n1512 0 0 0\n1600 8 0 0\n1612 0 0 0\n")       # coin (button 3), start (button 4)
            steer = [(0, 100), (100, 0), (0, -100), (-100, 0), (100, 100), (-100, -100)]
            for k, fr in enumerate(range(1900, 4500, 8)):
                x, y = steer[(fr // 400) % len(steer)]
                f.write(f"{fr} {k & 1} {x} {y}\n")
        env = dict(os.environ, SIM_SD_DIR=d, SIM_VDUMP=os.path.join(td, "chip.vdump"))
        env.pop("SIM_POKE", None); env.pop("SIM_POKE_AT", None)
        r = subprocess.run([sim, ROMZIP, "4500", script], cwd=os.path.join(REPO, "cart"), env=env, capture_output=True, text=True, timeout=1800)
        if check(r.returncode == 0 and "ok:" in r.stdout, "cart_sim runs a scripted game over a restored table (1ST 500)"):
            import hud as H
            vis = H.visible_colours()
            def prow(v, row):
                return "".join((H.tile_char(c) or " ") if vis[col] else " " for c, col in (H.panel(v, row, k) for k in range(8))).strip()
            seen = [(f["frame"], prow(f["vram"], 3), prow(f["vram"], 5)) for f in H.read_frames(env["SIM_VDUMP"])]
            before = [x for x in seen if 1200 <= x[0] < 1500]
            beat = [x for x in seen if x[2].isdigit() and int(x[2]) > 500]
            check(before and all(x[1] == "500" for x in before), "chip: HI-SCORE 500 before the game")
            check(beat and all(x[1] == x[2] for x in beat),
                  f"chip: once the score passes 500, HI-SCORE shows the score ({len(beat)} dumps; first mismatch "
                  f"{next((x for x in beat if x[1] != x[2]), None)})")
        # no file
        d = sdir("none")
        ok, scr = run(d, 2100)
        if check(ok, "cart_sim runs with an empty SD folder"):
            h = [h for f, h, b in scr if f == 2000]
            check(h == ["20000"] and not os.path.exists(os.path.join(d, ".conf", "VEXONIAN.HI")),
                  f"no file: HI-SCORE 20000 at frame 2000 ({h}) and no file written")
        # corrupt file
        bad = _hs_file(table, bad_sum=True)
        d = sdir("corrupt", bad)
        ok, scr = run(d, 2100)
        if check(ok, "cart_sim runs with a corrupt file"):
            h = [h for f, h, b in scr if f == 2000]
            check(h == ["20000"] and open(os.path.join(d, ".conf", "VEXONIAN.HI"), "rb").read() == bad,
                  f"corrupt file: defaults kept (HI-SCORE {h} at frame 2000) and the file left as it was")
    main_c = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    blocks = re.findall(r"#ifndef NO_PI(.*?)#(?:endif|else)", main_c, re.S)
    check("hiscore_frame(" in main_c, "cart/src/main.c calls hiscore_frame(")
    check(any("uvm2_sd_write" in b and ".conf/VEXONIAN.HI" in b for b in blocks) or
          (any("uvm2_sd_write" in b for b in blocks) and '".conf/VEXONIAN.HI"' in main_c),
          "main.c writes .conf/VEXONIAN.HI with uvm2_sd_write inside #ifndef NO_PI")
    mk = open(os.path.join(REPO, "cart", "Makefile")).read()
    m = re.search(r"^UVM2_SRCS\s*=.*$", mk, re.M)
    check(m is not None and "src/hiscore.c" in m.group(0), "src/hiscore.c is in UVM2_SRCS")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "uvm2", "JACK=1"], capture_output=True, text=True, timeout=1800)
    check(r.returncode == 0 and "Build OK" in r.stdout, "make -C cart uvm2 JACK=1 links the jack image")
    print("-- gate 26 (regression: renderer, cart_sim, the cart image) --")
    task26()


def task31():
    """P1-11: the landscape layout (SCREEN HORIZONTAL): the C HUD in landscape == tools/hud.py --landscape; main.c
    declares the SCREEN option and draws the 280 x 224 canvas when the kit says the drawing is rotated."""
    vec = os.path.join(REPO, "prototype", "out", "session2", "vector")
    frames = os.path.join(vec, "frames.txt")
    if not os.path.exists(frames):
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "vector_frame.py"),
                        os.path.join(REPO, "prototype", "out", "session2"), "--export", "--sheet", "2"],
                       check=True, capture_output=True)
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/hud.py", "tools/vector_frame.py",
                        "tools/art_sheet.py", "prototype/art/designs.json"], cwd=REPO)
    check(r.returncode == 0, "the references (tools/hud.py, vector_frame.py, art_sheet.py, designs.json) are unchanged")
    hdr = os.path.join(REPO, "cart", "src", "art_tables.h")
    before = open(hdr).read() if os.path.exists(hdr) else None
    r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "art_to_c.py")], cwd=REPO, capture_output=True, text=True)
    check(r.returncode == 0 and before is not None and open(hdr).read() == before,
          "tools/art_to_c.py regenerates cart/src/art_tables.h identically (committed header is current)")
    check(re.search(r"art_hud_ship_l\b", open(hdr).read() if os.path.exists(hdr) else "") is not None,
          "art_tables.h has art_hud_ship_l (the ship icon at hud.L_SHIP_SCALE)")
    hh = open(os.path.join(REPO, "cart", "src", "hud.h")).read()
    check(re.search(r"void\s+hud_set_layout\s*\(\s*int\s+\w+\s*\)\s*;", hh) is not None,
          "hud.h declares void hud_set_layout(int landscape);")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/hud_replay"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/hud_replay builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    src = open(os.path.join(REPO, "cart", "src", "hud.c")).read()
    check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", src),
          "cart/src/hud.c uses no stdio, heap or floating point")
    if os.path.exists(ARM_GCC):
        r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                            "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/hud.c", "-o", os.devnull, "-Icart/src",
                            "-I" + os.path.join(KIT, "sdk/uvm2-sdk")], cwd=REPO, capture_output=True, text=True)
        check(r.returncode == 0, "hud.c compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
              ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    z = zipfile.ZipFile(ROMZIP)
    with tempfile.TemporaryDirectory() as td:
        pal, lut = os.path.join(td, "pal.bin"), os.path.join(td, "lut.bin")
        open(pal, "wb").write(z.read("bos1-6.6b"))
        open(lut, "wb").write(z.read("bos1-5.4m"))
        tool = os.path.join(REPO, "cart", "build", "hud_replay")

        def ref(fr, name, land):
            out = os.path.join(td, name)
            subprocess.run([sys.executable, os.path.join(REPO, "tools", "hud.py"), fr, out] + (["--landscape"] if land else []),
                           check=True, capture_output=True)
            return read_strokes(out)

        def run(fr, name, land):
            out = os.path.join(td, name)
            r = subprocess.run([tool, fr, pal, lut, out] + (["landscape"] if land else []), capture_output=True, text=True,
                               timeout=600)
            return read_strokes(out) if r.returncode == 0 and os.path.exists(out) else {}
        for land, name in ((False, "portrait"), (True, "landscape")):
            want, got = ref(frames, name + "_ref.txt", land), run(frames, name + "_got.txt", land)
            exact, bad = compare_strokes(want, got)
            nw = sum(len(v) for v in want.values()); ng = sum(len(v) for v in got.values())
            if not check(exact >= int(0.999 * len(want)) and abs(ng - nw) <= nw // 2000,
                         f"{name}: {exact} of {len(want)} frames stroke-for-stroke equal to tools/hud.py (need 99.9 %); "
                         f"strokes {ng} vs {nw}"):
                print("  first differing frames:", bad[:10])
            if land:
                e0, _ = compare_strokes(ref(frames, "p_again.txt", False), got)
                check(e0 < 0.1 * len(want), f"the landscape output is not the portrait one ({e0} frames equal to portrait)")
                mut = os.path.join(td, "mut.txt")
                with open(mut, "w") as fh:
                    for line in open(frames):
                        if line.startswith("V "):
                            v = bytearray.fromhex(line.split()[1])
                            for base in (0, 0x800):
                                a, b = base + 3 * 32, base + 5 * 32
                                v[a:a + 32], v[b:b + 32] = v[b:b + 32], v[a:a + 32]
                            line = "V " + v.hex() + "\n"
                        fh.write(line)
                e2, _ = compare_strokes(want, run(mut, "mut_out.txt", True))
                check(e2 < 0.9 * len(want), f"landscape: a copy with the score rows swapped is caught ({e2} frames still equal)")
    main_c = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    check(re.search(r"uvm2_config_game\s*\([^;]*UVM2_SETTING_ROTATE", main_c) is not None,
          "main.c declares UVM2_SETTING_ROTATE in uvm2_config_game (the OPTIONS screen gets its SCREEN line)")
    check("hud_set_layout(" in main_c and "uvm2_draw_rotated()" in main_c,
          "main.c calls hud_set_layout( and reads uvm2_draw_rotated()")
    check(re.search(r"280\s*\*\s*16", main_c) is not None and re.search(r"224\s*\*\s*16", main_c) is not None,
          "main.c still names both canvas sides (224 * 16, 280 * 16)")
    print("-- gate 26 (regression: renderer, cart_sim, the cart image) --")
    task26()


SPEECH_SMP_HARNESS = r"""
#include <stdio.h>
#include <stdint.h>
#include "speech_smp.h"
static uint8_t rom[12288], out[65536];
int main(int argc, char **argv)
{
    FILE *f = fopen(argv[1], "rb");
    const uint8_t *blob[16];
    uint32_t used, k, i;
    if (!f || fread(rom, 1, sizeof rom, f) != sizeof rom) return 1;
    fclose(f);
    used = speech_smp_build(rom, out, sizeof out, blob);
    printf("USED %u\n", (unsigned)used);
    for (k = 0; k < 16; k++) {
        if (!blob[k]) continue;
        {
            uint32_t n = (uint32_t)blob[k][4] | (uint32_t)blob[k][5] << 8 | (uint32_t)blob[k][6] << 16 | (uint32_t)blob[k][7] << 24;
            uint32_t len = 8 + (n + 1) / 2;
            printf("B %u %u %u ", (unsigned)k, (unsigned)((blob[k] - out) & 3), (unsigned)(blob[k] - out + len <= used));
            for (i = 0; i < len; i++) printf("%02x", blob[k][i]);
            printf("\n");
        }
    }
    printf("SMALL %u\n", (unsigned)speech_smp_build(rom, out, 100, blob));
    return 0;
}
"""


def task32():
    """Speaker-mode speech: ay_map reserves channel C while a phrase plays (== tools/ay_frames.py with ROMs);
    speech_smp builds the kit's .vsmp per phrase (== ay_frames.speech_vsmp); main.c plays them with uvm2_smp_play."""
    log = os.path.join(REPO, "prototype", "out", "sound", "session2.txt")
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/ay_frames.py", "tools/speech52.py"], cwd=REPO)
    check(r.returncode == 0, "the references tools/ay_frames.py and tools/speech52.py are unchanged")
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import ay_frames as AF
    import speech52 as SP
    rom = SP.load_rom(ROMZIP)
    for src in ("ay_map.c", "speech_smp.c"):
        path = os.path.join(REPO, "cart", "src", src)
        if not check(os.path.exists(path), f"cart/src/{src} exists"):
            continue
        txt = open(path).read()
        check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", txt),
              f"cart/src/{src} uses no stdio, heap or floating point")
        if os.path.exists(ARM_GCC):
            r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                                "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/" + src, "-o", os.devnull, "-Icart/src"],
                               cwd=REPO, capture_output=True, text=True)
            check(r.returncode == 0, f"{src} compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
                  ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/ay_replay"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/ay_replay builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    tool = os.path.join(REPO, "cart", "build", "ay_replay")
    with tempfile.TemporaryDirectory() as td:
        sbin = os.path.join(td, "speech.bin")
        open(sbin, "wb").write(rom)

        def both(logp, name, with_rom):
            want, got = os.path.join(td, name + "_want.txt"), os.path.join(td, name + "_got.txt")
            subprocess.run([sys.executable, os.path.join(REPO, "tools", "ay_frames.py"), logp, want] +
                           ([ROMZIP] if with_rom else []), check=True)
            r = subprocess.run([tool, logp, got] + ([sbin] if with_rom else []), capture_output=True, text=True, timeout=300)
            w = open(want).read().splitlines()
            g = open(got).read().splitlines() if r.returncode == 0 and os.path.exists(got) else []
            return w, g, sum(1 for a, b in zip(w, g) if a == b)
        for with_rom, name in ((False, "without the speech ROM (as before)"), (True, "with the speech ROM")):
            w, g, same = both(log, "r%d" % with_rom, with_rom)
            if not check(len(g) == len(w) and same == len(w),
                         f"{name}: {same} of {len(w)} frames identical to tools/ay_frames.py (need all; got {len(g)} lines)"):
                for i in [i for i, (a, b) in enumerate(zip(w, g)) if a != b][:5]:
                    print("   want", w[i], "\n   got ", g[i])
            if with_rom:
                res = sum(1 for l in w if l.endswith("--"))
                check(res >= 1500, f"{res} frames reserve channel C for speech (need 1,500: session 2 has 27 phrases)")
                quiet = os.path.join(td, "nospeech.txt")
                with open(quiet, "w") as fh:
                    for line in open(log):
                        if not line.startswith("S "):
                            fh.write(line)
                wq = os.path.join(td, "nospeech_want.txt")
                subprocess.run([sys.executable, os.path.join(REPO, "tools", "ay_frames.py"), quiet, wq, ROMZIP], check=True)
                d = sum(1 for a, b in zip(open(wq).read().splitlines(), g) if a != b)
                check(d >= 1500, f"the comparison can fail: the log without its speech differs in {d} frames")
        # the .vsmp builder
        hc = os.path.join(td, "h.c")
        open(hc, "w").write(SPEECH_SMP_HARNESS)
        exe = os.path.join(td, "h")
        r = subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-I" + os.path.join(REPO, "cart", "src"), hc,
                            os.path.join(REPO, "cart", "src", "speech_smp.c"), "-o", exe], capture_output=True, text=True)
        if check(r.returncode == 0, "the speech_smp harness builds (speech_smp.h / speech_smp.c)" +
                 ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300])):
            out = subprocess.run([exe, sbin], capture_output=True, text=True, timeout=60).stdout.splitlines()
            got = {int(l.split()[1]): l.split()[2:] for l in out if l.startswith("B ")}
            want = AF.speech_vsmp(rom)
            ok = set(got) == set(want) and all(got[k][0] == "0" and got[k][1] == "1" and
                                               bytes.fromhex(got[k][2]) == want[k] for k in want)
            check(ok, f"speech_smp_build: {len(want)} phrases, each a 4-byte-aligned .vsmp inside the used bytes, "
                      f"equal to ay_frames.speech_vsmp (got phrases {sorted(got)})")
            check(any(l == "SMALL 0" for l in out), "speech_smp_build returns 0 when the buffer is too small (100 bytes)")
    main_c = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    blocks = re.findall(r"#ifndef NO_PI(.*?)#(?:endif|else)", main_c, re.S)
    check(any("uvm2_smp_play(" in b for b in blocks), "main.c calls uvm2_smp_play( inside #ifndef NO_PI")
    check("speech_smp_build(" in main_c and "uvm2_smp_stop(" in main_c, "main.c calls speech_smp_build( and uvm2_smp_stop(")
    check(re.search(r"0xFF", main_c[main_c.find("static void sound_out"):][:1500]) is not None,
          "sound_out skips the register the mapping leaves to the kit (0xFF)")
    mk = open(os.path.join(REPO, "cart", "Makefile")).read()
    m = re.search(r"^UVM2_SRCS\s*=.*$", mk, re.M)
    check(m is not None and "src/speech_smp.c" in m.group(0), "src/speech_smp.c is in UVM2_SRCS")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "uvm2", "JACK=1"], capture_output=True, text=True, timeout=1800)
    check(r.returncode == 0 and "Build OK" in r.stdout, "make -C cart uvm2 JACK=1 links the jack image")
    print("-- gate 26 (regression: renderer, cart_sim, the speaker cart image) --")
    task26()


def task33():
    """JACK: the 54xx's own program (54xx.bin from the player's namco54.zip) on an MB88 core and Bosconian's 54xx
    circuit, in C == tools/sound54.py sample for sample; main.c uses it when namco54.zip is on the card."""
    NAMCO54 = os.path.join(REPO, "roms", "namco54.zip")
    log = os.path.join(REPO, "prototype", "out", "sound", "session2.txt")
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "tools/sound54.py", "tools/noise54.py"], cwd=REPO)
    check(r.returncode == 0, "the references tools/sound54.py and tools/noise54.py are unchanged")
    if not check(os.path.exists(NAMCO54), "roms/namco54.zip (the player's own) is there"):
        return
    rom54 = zipfile.ZipFile(NAMCO54).read("54xx.bin")
    for src in ("mb88.c", "sound54.c"):
        path = os.path.join(REPO, "cart", "src", src)
        if not check(os.path.exists(path), f"cart/src/{src} exists"):
            continue
        txt = open(path).read()
        check(not re.search(r"\b(printf|fprintf|malloc|calloc|free|fopen)\s*\(|#include\s*<stdio.h>|\b(float|double)\b", txt),
              f"cart/src/{src} uses no stdio, heap or floating point")
        if os.path.exists(ARM_GCC):
            r = subprocess.run([ARM_GCC, "-mthumb", "-mcpu=cortex-m33", "-mfloat-abi=soft", "-ffreestanding", "-O2",
                                "-std=gnu11", "-Wall", "-Werror", "-c", "cart/src/" + src, "-o", os.devnull, "-Icart/src"],
                               cwd=REPO, capture_output=True, text=True)
            check(r.returncode == 0, f"{src} compiles for the cart (arm-none-eabi-gcc -Wall -Werror)" +
                  ("" if r.returncode == 0 else ": " + r.stderr.strip()[:300]))
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/sound54_replay"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/sound54_replay builds"):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return
    tool = os.path.join(REPO, "cart", "build", "sound54_replay")
    with tempfile.TemporaryDirectory() as td:
        rb = os.path.join(td, "54xx.bin")
        open(rb, "wb").write(rom54)
        want_p, got_p = os.path.join(td, "want.raw"), os.path.join(td, "got.raw")
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "sound54.py"), "raw", NAMCO54, log, want_p], check=True)
        import time
        t0 = time.time()
        r = subprocess.run([tool, rb, log, got_p], capture_output=True, text=True, timeout=600)
        dt = time.time() - t0
        want = open(want_p, "rb").read()
        got = open(got_p, "rb").read() if r.returncode == 0 and os.path.exists(got_p) else b""
        n = len(want) // 2
        same = sum(1 for i in range(0, min(len(want), len(got)), 2) if want[i:i + 2] == got[i:i + 2])
        if not check(len(got) == len(want) and same == n,
                     f"sound54_replay: {same} of {n} samples equal to tools/sound54.py (need all; got {len(got) // 2})"):
            first = next((i // 2 for i in range(0, min(len(want), len(got)), 2) if want[i:i + 2] != got[i:i + 2]), None)
            print("  first differing sample:", first, "frame", None if first is None else first // 528)
        check(dt < 20, f"sound54_replay renders the session's {n / 32000:.0f} s in {dt:.1f} s on this host (need < 20)")
        # the comparison can fail: shots (54xx command 0x5x) turned into type-B bursts (0x2x) in the log
        mut = os.path.join(td, "mut.txt")
        with open(mut, "w") as fh:
            for line in open(log):
                p = line.split()
                if p[0] == "N" and p[2][0] == "5" and len(p[2]) == 2:
                    line = f"N {p[1]} 2{p[2][1]}\n"
                fh.write(line)
        mut_p = os.path.join(td, "mut.raw")
        subprocess.run([tool, rb, mut, mut_p], capture_output=True, text=True, timeout=600)
        mg = open(mut_p, "rb").read() if os.path.exists(mut_p) else b""
        diff = sum(1 for i in range(0, min(len(want), len(mg)), 2) if want[i:i + 2] != mg[i:i + 2])
        check(diff > 100000, f"the comparison can fail: shots turned into type-B bursts change {diff} samples")
    main_c = open(os.path.join(REPO, "cart", "src", "main.c")).read()
    check("namco54.zip" in main_c and "54xx.bin" in main_c, "main.c loads 54xx.bin from namco54.zip")
    check("sound54_frame(" in main_c and "noise54_frame(" in main_c,
          "main.c calls sound54_frame( and keeps noise54_frame( for a card without namco54.zip")
    mk = open(os.path.join(REPO, "cart", "Makefile")).read()
    m = re.search(r"^UVM2_SRCS\s*=.*$", mk, re.M)
    check(m is not None and "src/mb88.c" in m.group(0) and "src/sound54.c" in m.group(0), "src/mb88.c and src/sound54.c are in UVM2_SRCS")
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "uvm2", "JACK=1"], capture_output=True, text=True, timeout=1800)
    check(r.returncode == 0 and "Build OK" in r.stdout, "make -C cart uvm2 JACK=1 links the jack image")
    print("-- gate 24 (regression: the noise54 model, the fallback) --")
    task24()
    print("-- gate 26 (regression: renderer, cart_sim, the speaker cart image) --")
    task26()


def task34():
    """The 54xx interpreter with its registers in locals: task 33's exactness, mb88_run with the state in local
    scalars, and >= 1.25x Task 33's speed on the host (the console figure is the orchestrator's)."""
    task33()
    src = open(os.path.join(REPO, "cart", "src", "mb88.c")).read()
    m = re.search(r"^int mb88_run\([^)]*\)\s*\{", src, re.M)
    if not check(m is not None, "mb88_run( is defined in cart/src/mb88.c"):
        return
    depth, i = 1, m.end()
    while depth and i < len(src):
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    body = src[m.end():i]
    n_c = body.count("c->")
    check(n_c <= 40, f"mb88_run uses c-> at most 40 times (the copies in and out; got {n_c})")
    check(not re.search(r"struct\s+mb88\s+\w+\s*=", body),
          "mb88_run keeps the registers in scalar locals, not a local struct mb88 copy (that stayed on the stack)")
    NAMCO54 = os.path.join(REPO, "roms", "namco54.zip")
    if check(os.path.exists(NAMCO54), "roms/namco54.zip is there (the timing runs on it)"):
        import time
        log = os.path.join(REPO, "prototype", "out", "sound", "session2.txt")
        rom54 = zipfile.ZipFile(NAMCO54).read("54xx.bin")
        with tempfile.TemporaryDirectory() as td:
            old = os.path.join(td, "old")
            os.makedirs(old)
            for f in ("mb88.c", "mb88.h", "sound54.c", "sound54.h"):
                data = subprocess.run(["git", "show", "655821b:cart/src/" + f], cwd=REPO, capture_output=True).stdout
                open(os.path.join(old, f), "wb").write(data)
            old_exe = os.path.join(td, "old_replay")
            r = subprocess.run(["cc", "-std=gnu11", "-O2", "-I" + old, os.path.join(REPO, "cart", "tools", "sound54_replay.c"),
                                os.path.join(old, "sound54.c"), os.path.join(old, "mb88.c"), "-o", old_exe],
                               capture_output=True, text=True)
            if not check(r.returncode == 0, "Task 33's sound54_replay (655821b) builds for the timing baseline"):
                return
            rb = os.path.join(td, "54xx.bin")
            open(rb, "wb").write(rom54)
            new_exe = os.path.join(REPO, "cart", "build", "sound54_replay")

            def best(exe):
                ts = []
                for _ in range(5):
                    t0 = time.perf_counter()
                    subprocess.run([exe, rb, log, os.path.join(td, "o.raw")], check=True, capture_output=True)
                    ts.append(time.perf_counter() - t0)
                return min(ts)
            t_old, t_new = best(old_exe), best(new_exe)
            check(t_new * 1.25 <= t_old, f"sound54_replay is >= 1.25x Task 33's speed on the host "
                                         f"(best of 5: {t_new:.3f} s vs {t_old:.3f} s, {t_old / t_new:.2f}x)")


def task35():
    """The wait-loop fast-forward (machine.c, machine_ffwd) changes nothing but the time it takes: on every recording
    the shared RAM after every frame, the interrupt counts per frame, the 52xx bytes and the star registers are the
    same with it as without; it skips at least 15% of the play session's cycles; and a mutated turn length fails."""
    r = subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/host_run"], capture_output=True, text=True)
    if not check(r.returncode == 0, "make -C cart build/host_run builds"):
        return
    base = {"IDLE": "3139,0,a6"}
    with tempfile.TemporaryDirectory() as td:
        def run(name, ffwd, frames=100000):
            env = dict(base)
            out = {}
            for k in ("DUMP", "STATS", "SPEECH", "STARREGS"):
                out[k] = os.path.join(td, f"{k}{ffwd}")
                env["HOST_" + k] = out[k]
            if ffwd:
                env["FFWD"] = str(ffwd)
            r = host_run(os.path.join(IO, name), frames, env)
            skipped = re.search(r"fast-forwarded cycles (\d+)", r.stdout)
            tail = [l for l in r.stdout.splitlines() if not l.startswith("fast-forwarded")]
            return out, tail, int(skipped.group(1)) if skipped else 0, r.returncode
        for name in ("session2-a", "attract-a", "session1-a", "attract-b", "session1-b"):
            if not os.path.isdir(os.path.join(IO, name)):
                check(False, f"recording {name} is there")
                continue
            a, ta, _, rc0 = run(name, 0)
            want = {k: open(v, "rb").read() for k, v in a.items()}
            b, tb, skipped, rc1 = run(name, 7)
            same = all(open(b[k], "rb").read() == want[k] for k in want) and ta == tb and rc0 == 0 and rc1 == 0
            frames = len(want["DUMP"]) // 6144
            check(same and frames > 5000, f"{name}: RAM after each of {frames} frames, interrupt counts, 52xx bytes, "
                  f"star registers and totals identical with the fast-forward ({skipped:,} cycles skipped)")
            if name == "session2-a":
                total = frames * 50688 * 3
                check(skipped >= 0.15 * total, f"session2-a: {100.0 * skipped / total:.1f}% of all cycles skipped (>= 15%)")
                for bit in (1, 2, 4):
                    c, tc, sk, _ = run(name, bit)
                    check(all(open(c[k], "rb").read() == want[k] for k in want) and sk > 0,
                          f"session2-a: loop bit {bit} alone identical ({sk:,} cycles skipped)")
    src_path = os.path.join(REPO, "cart", "src", "machine.c")
    src = open(src_path).read()
    check("machine_ffwd = 7" in open(os.path.join(REPO, "cart", "src", "main.c")).read(), "main.c turns machine_ffwd on (7)")
    # mutation: a wrong turn length for the sub's poll must break the identity (the gate can fail)
    mut = src.replace("        *elapsed = 32;\n        return 32;", "        *elapsed = 32;\n        return 27;", 1)
    if check(mut != src, "the sub poll's turn length is where the mutation expects it"):
        try:
            open(src_path, "w").write(mut)
            subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/host_run"], capture_output=True, text=True)
            with tempfile.TemporaryDirectory() as td:
                e0 = dict(base, HOST_DUMP=os.path.join(td, "a"))
                e1 = dict(base, HOST_DUMP=os.path.join(td, "b"), FFWD="7")
                host_run(os.path.join(IO, "session1-a"), 3000, e0)
                host_run(os.path.join(IO, "session1-a"), 3000, e1)
                check(open(os.path.join(td, "a"), "rb").read() != open(os.path.join(td, "b"), "rb").read(),
                      "mutation (sub poll turn 27 instead of 32): the RAM differs within 3000 frames")
        finally:
            open(src_path, "w").write(src)
            subprocess.run(["make", "-C", os.path.join(REPO, "cart"), "build/host_run"], capture_output=True, text=True)


TASKS = {35: task35, 2: task2, 3: task3, 4: task4, 5: task5, 13: task13, 14: task14, 15: task15, 17: task17, 18: task18, 19: task19, 20: task20, 21: task21, 22: task22, 23: task23, 24: task24, 25: task25, 26: task26, 28: task28, 29: task29, 30: task24, 31: task31, 32: task32, 33: task33, 34: task34}

if __name__ == "__main__":
    n = int(sys.argv[1])
    if n not in TASKS:
        print(f"GATE FAIL: no gate for task {n}")
        sys.exit(1)
    print(f"gate for task {n}")
    TASKS[n]()
    if fails:
        print(f"GATE FAIL: {len(fails)} check(s) failed")
        sys.exit(1)
    print("GATE PASS")
