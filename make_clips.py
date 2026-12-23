#!/usr/bin/env python3
"""Builds lip-sync test clips and checks each finished file. See README.md.

Every clip: black, then 12 full-screen flashes with a beep starting on the same frame.
The period (44 frames at 23.976 fps = 88088 samples) stays within 0.5 ms of the 512-sample
DTS frame grid from one flash to the next. What is left over is measured per flash from the
finished file and stored in manifest.json, so it can be subtracted from a measurement.

Needs Python 3.9+, numpy and ffmpeg/ffprobe. Formats whose sample is missing are skipped.
"""
import concurrent.futures as cf, json, math, pathlib, re, struct, subprocess
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent
SAMPLES_DIR, OUT = ROOT / "samples", ROOT / "clips"
SRC = OUT / "parts"
FS, SPF = 48000, 2002                      # audio samples per video frame at 24000/1001
FIRST, PERIOD, FLASH, N = 88, 44, 4, 12    # frames
FRAMES = FIRST + PERIOD * N + PERIOD
SAMPLES = FRAMES * SPF
STARTS = [(FIRST + PERIOD * k) * SPF for k in range(N)]


def run(cmd, **k):
    r = subprocess.run(cmd, capture_output=True, **k)
    if r.returncode:
        raise RuntimeError(f"{cmd[:6]}...\n{r.stderr.decode(errors='replace')[-1500:]}")
    return r.stdout


def ff(*a, **k):
    return run(["ffmpeg", "-v", "error", "-y", *map(str, a)], **k)


def sample(stem):
    """Files the user put in samples/, for example samples/dtshd51.mkv or samples/dtshd51-2.dts."""
    return sorted(p for p in SAMPLES_DIR.glob(stem + "*") if p.is_file())


# ---------- video ----------
# The picture only ever shows two 44-frame segments (black, and flash-then-black), so each is
# encoded once and repeated.
X265 = ("log-level=error:pools=4:keyint=44:min-keyint=44:scenecut=0:bframes=0:hdr10=1:repeat-headers=1:"
        "vbv-maxrate=40000:vbv-bufsize=40000:master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,1):max-cll=1000,200")
PQ = "setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc:range=tv"


def dv_record():
    """The first Dolby Vision metadata record (HEVC NAL type 62) of samples/dv.*, a profile 8.1 file."""
    d = ff("-i", sample("dv")[0], "-map", "0:v:0", "-c", "copy", "-frames:v", 60, "-f", "hevc", "-")
    p = [m.end() for m in re.finditer(b"\0\0\1", d)]
    for a, b in zip(p, p[1:] + [len(d) + 3]):
        if (d[a] >> 1) & 63 == 62:
            return d[a:b - 3].rstrip(b"\0")
    raise RuntimeError("samples/dv.*: no Dolby Vision metadata found in the first 60 frames")


def segment(kind, flash):
    dst = SRC / f"seg_{kind}_{'flash' if flash else 'black'}.mkv"
    on = f"lt(n,{FLASH})" if flash else "0"
    if kind == "sdr":
        src = f"color=black:s=1920x1080:r=24000/1001,format=yuv420p,lutyuv=y=200:enable='{on}',setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
        ff("-f", "lavfi", "-i", src, "-frames:v", PERIOD, "-c:v", "libx264", "-preset", "veryfast", "-crf", 16, "-bf", 0, "-g", PERIOD, dst)
        return dst
    # PQ code 573 is about 200 nits: bright for the sensor, below the OLED's full-screen limiter.
    src = f"color=black:s=3840x2160:r=24000/1001,format=yuv420p10le,lutyuv=y=573:enable='{on}',{PQ}"
    enc = ["-c:v", "libx265", "-preset", "ultrafast", "-crf", 18, "-x265-params", X265]
    if kind == "hdr10":
        ff("-f", "lavfi", "-i", src, "-frames:v", PERIOD, *enc, dst)
        return dst
    # Dolby Vision 8.1: put one static metadata record behind every picture, then let
    # x265 write it again with a correct stream header.
    raw = ff("-f", "lavfi", "-i", src, "-frames:v", PERIOD, *enc, "-f", "hevc", "-")
    rpu = b"\0\0\0\1" + dv_record()
    out, prev, seen = bytearray(), 0, False
    for s in (m.start() for m in re.finditer(b"\0\0\1", raw)):
        t, first = (raw[s + 3] >> 1) & 63, raw[s + 5] & 0x80
        if seen and (t >= 32 or first):    # next picture begins
            cut = s - 1 if raw[s - 1] == 0 else s
            out += raw[prev:cut] + rpu
            prev, seen = cut, False
        seen = seen or t < 32
    out += raw[prev:] + rpu
    tmp = dst.with_suffix(".hevc")
    tmp.write_bytes(out)
    ff("-r", "24000/1001", "-i", tmp, *enc, "-dolbyvision", 1, "-strict", -2, dst)
    tmp.unlink()
    return dst


def video(kind):
    dst = SRC / f"video_{kind}.mkv"
    if dst.exists():
        return
    black, flash = segment(kind, False), segment(kind, True)
    order = [black] * (FIRST // PERIOD) + [flash] * N + [black]
    lst = SRC / f"list_{kind}.txt"
    lst.write_text("".join(f"file '{p.name}'\nduration {PERIOD * 1001 / 24000:.9f}\n" for p in order))
    ff("-f", "concat", "-i", lst, "-c", "copy", "-bsf:v", "setts=pts=N*1001/24000/TB:dts=N*1001/24000/TB", dst)


# ---------- audio ----------
def wav(channels, center=2):
    p = SRC / f"beeps_{channels}.wav"
    if not p.exists():
        x = np.zeros((SAMPLES, channels), np.int16)
        t = np.arange(int(0.040 * FS)) / FS
        beep = (0.5 * 32767 * np.sin(2 * np.pi * 1500 * t)).astype(np.int16)
        for s in STARTS:
            x[s:s + len(beep), center] = beep
        d = x.tobytes()
        p.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(d)) + b"WAVEfmt " +
                      struct.pack("<IHHIIHH", 16, 1, channels, FS, FS * 2 * channels, 2 * channels, 16) + b"data" + struct.pack("<I", len(d)) + d)
    return p


def dts_split(d):
    p = [m.start() for m in re.finditer(b"\x7f\xfe\x80\x01", d)]
    return [d[a:b] for a, b in zip(p, p[1:])]


def decode(path, ch):
    return np.frombuffer(ff("-i", path, "-f", "s16le", "-c:a", "pcm_s16le", "-"), np.int16).reshape(-1, ch)


def dts_pulses(srcs, ch, dst):
    """No free DTS-HD MA encoder exists. Join silent frames with 4 loud ones (43 ms) from a sample.

    The first loud frame fades in over about 4 ms, because the DTS core filter starts cold. The
    core is bit-exact by design (the lossless layer depends on it), so a soundbar does the
    same, and measure() includes it."""
    def tries(src):
        fr = dts_split(src.read_bytes())
        pcm = decode(src, ch).astype(np.float32)
        n = min(len(fr), len(pcm) // 512) - 1
        rms = np.sqrt((pcm[:n * 512].reshape(n, 512, ch) ** 2).mean((1, 2)))
        around = np.array([rms[max(0, i - 2):i + 3].max() for i in range(n)])
        quiet = np.nonzero(around[2:] == 0)[0] + 2
        if not len(quiet):
            quiet = np.nonzero(around[2:] < 2)[0] + 2
        if not len(quiet):
            return []
        sil = fr[min(quiet, key=lambda i: len(fr[i]))]
        edge = np.abs(np.diff(pcm.sum(1), prepend=0))[:n * 512].reshape(n, 512)[:, :300].max(1)[:n - 4]
        picks, out = [], []
        for k in np.argsort(-edge):        # strongest starts, not all from the same moment
            if all(abs(k - q) > 8 for q in picks):
                picks.append(k)
            if len(picks) == 5:
                break
        for k in picks:
            t = SRC / f"try_{src.stem}_{k}.dts"
            t.write_bytes(sil * 40 + b"".join(fr[k:k + 4]) + sil * 40)
            y = np.abs(np.diff(decode(t, ch).astype(np.float32).sum(1)))
            t.unlink()
            head, before = y[40 * 512:40 * 512 + 300].max(), y[:40 * 512 - 1].max()
            if before < 0.02 * head:
                out.append((float(head), src.name, int(k), sil, fr[k:k + 4]))
        return out

    with cf.ThreadPoolExecutor(4) as ex:
        found = [x for r in ex.map(tries, srcs) for x in r]
    if not found or max(found)[0] < 400:
        raise RuntimeError("no usable DTS-HD pulse found")
    head, name, at, sil, loud = max(found, key=lambda x: x[0])
    seq = [sil] * (SAMPLES // 512)
    first, step = round((STARTS[0] + 11 * 12) / 512), round(PERIOD * SPF / 512)
    for k in range(N):                     # constant step: 0.5 ms drift per beep, never a 10 ms jump
        f = first + step * k
        seq[f:f + 4] = loud
    dst.write_bytes(b"".join(seq))
    print(f"  DTS-HD MA {ch} ch: pulse from {name} frame {at}, edge strength {head:.0f}")


def dts_sources(stem, ch):
    """The first 45 s of the DTS-HD MA track of each sample, without re-encoding."""
    out = []
    for p in sample(stem):
        s = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_streams", "-of", "json", str(p)]))["streams"]
        k = next((i for i, x in enumerate(s) if "DTS-HD MA" in x.get("profile", "") and x["channels"] == ch), None)
        if k is None:
            print(f"  {p.name}: no DTS-HD MA track with {ch} channels, ignored")
            continue
        dst = SRC / f"src_{p.stem}.dts"
        ff("-i", p, "-map", f"0:a:{k}", "-c", "copy", "-t", 45, "-f", "dts", dst)
        out.append(dst)
    if not out:
        raise RuntimeError(f"samples/{stem}*: no usable file")
    return out


ENCODE = {"truehd51.thd": ["truehd", "-strict", -2], "eac3.ec3": ["eac3", "-b:a", "640k"],
          "ac3.ac3": ["ac3", "-b:a", "640k"], "dts.dts": ["dca", "-strict", -2, "-b:a", "1509k"]}
NEEDS = {"dv": "dv", "atmos.thd": "atmos", "dtshd51.dts": "dtshd51", "dtshd71.dts": "dtshd71"}   # part -> sample


def audio(name):
    dst = SRC / name
    if dst.exists():
        return
    if name in ENCODE:
        ff("-i", wav(6), "-c:a", *ENCODE[name], dst)
    elif name == "atmos.thd":
        dst.write_bytes(sample("atmos")[0].read_bytes())
    else:
        dts_pulses(dts_sources(dst.stem, int(name[5]) + 1), int(name[5]) + 1, dst)


# ---------- clips: file, video, audio ----------
CLIPS = [
    ("01 DV TrueHD Atmos 7.1", "dv", "atmos.thd"),
    ("02 SDR DTS-HD MA 5.1", "sdr", "dtshd51.dts"),
    ("03 DV DTS-HD MA 5.1", "dv", "dtshd51.dts"),
    ("04 DV DTS-HD MA 7.1", "dv", "dtshd71.dts"),
    ("05 SDR E-AC3 5.1", "sdr", "eac3.ec3"),
    ("06 DV E-AC3 5.1", "dv", "eac3.ec3"),
    ("07 HDR10 DTS-HD MA 7.1", "hdr10", "dtshd71.dts"),
    ("08 HDR10 DTS-HD MA 5.1", "hdr10", "dtshd51.dts"),
    ("09 SDR AC3 5.1", "sdr", "ac3.ac3"),
    ("10 SDR DTS 5.1", "sdr", "dts.dts"),
    ("11 SDR TrueHD 5.1", "sdr", "truehd51.thd"),
    ("12 HDR10 E-AC3 5.1", "hdr10", "eac3.ec3"),
    ("13 HDR10 TrueHD Atmos 7.1", "hdr10", "atmos.thd"),
    ("14 HDR10 DTS 5.1", "hdr10", "dts.dts"),
    ("15 DV AC3 5.1", "dv", "ac3.ac3"),
]


def packets(path, sel):
    r = json.loads(run(["ffprobe", "-v", "error", "-select_streams", sel, "-show_entries", "packet=pts_time", "-of", "json", str(path)]))
    return sorted(float(p["pts_time"]) for p in r["packets"] if "pts_time" in p)


def check_flashes(path):
    y = np.frombuffer(ff("-i", path, "-map", "0:v:0", "-vf", "scale=16:8:flags=area,format=gray", "-f", "rawvideo", "-"), np.uint8).reshape(-1, 128).mean(1)
    want = {FIRST + PERIOD * k + j for k in range(N) for j in range(FLASH)}
    lit = set(np.nonzero(y > (y.min() + y.max()) / 2)[0].tolist())
    if lit != want:
        raise RuntimeError(f"{path.name}: flashes on wrong frames ({len(lit)} lit, {len(want)} expected)")


def onsets(pcm):
    """Beep starts in seconds: where a high-passed beep first reaches 30 % of its own peak."""
    a = math.exp(-2 * math.pi * 400 / FS)
    level, x1, y1, z = [], 0.0, 0.0, 0.0
    for x in pcm.tolist():
        y = a * (y1 + x - x1)
        z = a * (z + y - y1)
        x1, y1 = x, y
        level.append(abs(z))
    level, found, i, post = np.array(level), [], 1, FS * 4 // 1000
    while len(hit := np.nonzero(level[i:] > 60)[0]):
        k = i + int(hit[0])
        part = level[k:k + post + 1]
        edge = 0.3 * part.max()
        if (part >= edge).sum() * 3 < len(part):      # a click, not a beep
            i = k + post
            continue
        j = max(1, k - FS * 2 // 1000)
        j += int(np.nonzero(level[j:] >= edge)[0][0])
        lo, hi = level[j - 1], level[j]
        found.append((j - 1 + ((edge - lo) / (hi - lo) if lo < edge < hi else 1)) / FS)
        i = k + post + FS * 7 // 10
    return found


def measure(path):
    """Offset of each beep from its flash inside the finished file (ms, + = sound late)."""
    v = packets(path, "v:0")
    a0 = packets(path, "a:0")[0]
    ch = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_streams", "-of", "json", str(path)]))["streams"][0]
    pcm = np.frombuffer(ff("-i", path, "-map", "0:a:0", "-f", "s16le", "-c:a", "pcm_s16le", "-"), np.int16).reshape(-1, ch["channels"])
    mono = np.clip(pcm.astype(np.int32).sum(1), -32768, 32767).astype(np.int16)
    found = onsets(mono)
    if len(found) != N:
        raise RuntimeError(f"{path.name}: {len(found)} beeps found, {N} expected")
    return [round((a0 + t - v[FIRST + PERIOD * k]) * 1000, 3) for k, t in enumerate(found)], ch


def clip(c):
    name, vid, aud = c
    dst = OUT / f"{name}.mkv"
    ff("-i", SRC / f"video_{vid}.mkv", "-i", SRC / aud, "-map", "0:v", "-map", "1:a", "-c", "copy",
       "-metadata:s:a:0", "language=eng", "-metadata", f"title={name}", dst)
    truth, a = measure(dst)
    vs = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json", str(dst)]))["streams"][0]
    dv = [s for s in vs.get("side_data_list", []) if "dv_profile" in s]
    if (vid == "dv") != bool(dv) or (vid == "sdr") == (vs.get("color_transfer") == "smpte2084"):
        raise RuntimeError(f"{name}: wrong picture format")
    return {"file": dst.name, "truth_ms": truth,
            "audio": f"{a['codec_name']} {a.get('profile', '')} {a['channels']}ch".strip(), "video": vid + (f" p{dv[0]['dv_profile']}" if dv else "")}


def main():
    SRC.mkdir(parents=True, exist_ok=True)
    SAMPLES_DIR.mkdir(exist_ok=True)
    for ch in (6, 12):                     # beeps_12.wav is the input for the Atmos encoder
        wav(ch)
    todo = []
    for c in CLIPS:
        missing = [NEEDS[p] for p in c[1:] if p in NEEDS and not sample(NEEDS[p])]
        if missing:
            print(f"skipped  {c[0]:28s} needs samples/{' and samples/'.join(missing)}")
        else:
            todo.append(c)
    kinds = {c[1] for c in todo}
    with cf.ThreadPoolExecutor(4) as ex:
        for j in [ex.submit(audio, n) for n in {c[2] for c in todo}] + [ex.submit(video, k) for k in kinds]:
            j.result()
        list(ex.map(check_flashes, [SRC / f"video_{k}.mkv" for k in kinds]))
        res = list(ex.map(clip, todo))
    for r in res:
        t = r["truth_ms"]
        print(f"built    {r['file']:32s} {r['video']:6s} {r['audio']:34s} built-in offset {np.median(t):+6.2f} ms, range {max(t) - min(t):.2f}")
    (OUT / "manifest.json").write_text(json.dumps({"fps": [24000, 1001], "first_frame": FIRST, "period_frames": PERIOD, "events": N,
                                                   "duration_s": round(FRAMES * 1001 / 24000, 3), "clips": res}, indent=1))


if __name__ == "__main__":
    main()
