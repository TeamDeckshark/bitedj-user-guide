#!/usr/bin/env python3
"""Builds the demo USB stick the user-guide screenshots are taken with.

Everything here is made up: the artists, titles and albums are fictional, and
the audio is synthesized with ffmpeg (a four-on-the-floor kick, off-beat hats,
claps, a bass line, a lead and a pad in the track's key), so the screenshots
show realistic BPMs, keys and RGB waveforms without shipping anyone's music.

Writes into OUT_DIR (default: ./build/demo):

    DJ-USB/Music/*.flac              the tracks
    DJ-USB/Samples/*.flac            short one-shots for the Sampler page
    DJ-USB/_Serato_/database V2      a Serato library listing the tracks
    DJ-USB/_Serato_/Subcrates/*.crate

Usage: make_demo_drive.py [OUT_DIR]
"""

import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

DRIVE = "DJ-USB"

# file stem, title, artist, album, genre, key, bpm, length (s)
TRACKS = [
    ("midnight-ferry", "Midnight Ferry", "Lumen Drift", "Harbour Lights", "House", "Am", 124, 214),
    ("glass-canyon", "Glass Canyon", "Lumen Drift", "Harbour Lights", "House", "Em", 125, 198),
    ("paper-satellites", "Paper Satellites", "Okiro", "Low Orbit", "Deep House", "C", 122, 236),
    ("night-bus-home", "Night Bus Home", "Mira Vale", "Lanterns", "House", "Dm", 123, 207),
    ("copper-sun", "Copper Sun", "Okiro", "Low Orbit", "Techno", "Bm", 128, 221),
    ("tidal-lock", "Tidal Lock", "Hexfield", "Undertow", "Techno", "Am", 130, 245),
    ("velvet-static", "Velvet Static", "Mira Vale", "Lanterns", "Disco", "A", 118, 189),
    ("sundown-protocol", "Sundown Protocol", "Hexfield", "Undertow", "Techno", "D#m", 132, 252),
    ("afterglow", "Afterglow (Extended Mix)", "Sola & Tide", "Coastline", "House", "Cm", 126, 263),
    ("low-tide-radio", "Low Tide Radio", "Sola & Tide", "Coastline", "Deep House", "Fm", 120, 228),
    ("neon-orchard", "Neon Orchard", "Kalo", "Night Market", "House", "Gm", 124, 204),
    ("fog-lamps", "Fog Lamps", "Kalo", "Night Market", "Breaks", "C#m", 134, 196),
]

# Listed in the Serato library but not on the stick, so the browser shows a
# missing (red) row.
MISSING = ("lost-signal", "Lost Signal", "Okiro", "Low Orbit", "Techno", "F#m", 127, 230)

CRATES = {
    "Warm Up": ["paper-satellites", "night-bus-home", "velvet-static", "low-tide-radio"],
    "Peak Time": ["copper-sun", "tidal-lock", "sundown-protocol", "fog-lamps", "lost-signal"],
}

# file stem, ffmpeg aevalsrc expression, length (s)
SAMPLES = [
    ("Horn Stab", "0.4*sgn(sin(2*PI*311*t))*exp(-3*t)+0.3*sgn(sin(2*PI*415*t))*exp(-3*t)", 1.2),
    ("Riser", "0.4*(random(0)*2-1)*(t/4)+0.3*sin(2*PI*(200+300*t)*t)*(t/4)", 4.0),
    ("Sub Drop", "0.8*sin(2*PI*(90-15*t)*t)*exp(-0.8*t)", 3.0),
    ("Laser Zap", "0.5*sin(2*PI*(2000*exp(-6*t))*t)*exp(-4*t)", 0.8),
    ("Snare Roll", "0.5*(random(0)*2-1)*exp(-30*mod(t,0.125/(1+t)))*(0.3+t/3)", 2.0),
    ("Vocal Hey", "0.5*sin(2*PI*220*t+3*sin(2*PI*660*t))*exp(-5*t)*(1-exp(-60*t))", 0.6),
    ("Clap", "0.6*(random(0)*2-1)*(exp(-40*t)+0.5*exp(-40*abs(t-0.012)))", 0.4),
    ("Siren", "0.4*sin(2*PI*(600+200*sin(2*PI*1.5*t))*t)", 3.0),
    ("Rewind", "0.5*sin(2*PI*(800*exp(-1.5*t))*t)*(random(0)*0.3+0.7)*exp(-0.7*t)", 2.0),
]

NOTE_HZ = {
    "C": 65.41, "C#": 69.30, "D": 73.42, "D#": 77.78, "E": 82.41, "F": 87.31,
    "F#": 92.50, "G": 98.00, "G#": 103.83, "A": 55.00, "A#": 58.27, "B": 61.74,
}


def track_expression(key, bpm, length):
    """A drum, bass, lead and pad loop in `key` at `bpm`, with an intro, a
    breakdown and a drop, so the beat analysis has something to anchor its
    bars on."""
    minor = key.endswith("m")
    root = NOTE_HZ[key[:-1] if minor else key]
    beat = 60.0 / bpm
    bar = 4 * beat
    bars = int(length / bar)
    breakdown = (max(24, bars // 2 - 8), max(32, bars // 2))
    # Chord roots for a four-bar progression, as ratios of the tonic.
    prog = [1, 0.7937, 1.1892, 0.8909] if minor else [1, 0.7492, 0.8409, 0.6674]
    third = 1.1892 if minor else 1.2599

    tb = f"mod(t,{beat:.6f})"
    th = f"mod(t+{beat / 2:.6f},{beat:.6f})"
    nbar = f"floor(t/{bar:.6f})"
    in_break = f"between({nbar},{breakdown[0]},{breakdown[1] - 1})"
    ratio = (
        f"if(eq(mod({nbar},4),0),{prog[0]},if(eq(mod({nbar},4),1),{prog[1]},"
        f"if(eq(mod({nbar},4),2),{prog[2]},{prog[3]})))"
    )
    # Claps on beats 2 and 4, and a lead stepping through the chord on every
    # eighth note.
    tc = f"mod(t+{beat:.6f},{2 * beat:.6f})"
    t8 = f"mod(t,{beat / 2:.6f})"
    step = f"mod(floor(t/{beat / 2:.6f}),4)"
    lead_ratio = f"if(eq({step},0),1,if(eq({step},1),{third},if(eq({step},2),1.4983,2)))"

    kick = f"sin(2*PI*(48*{tb}+4.2*(1-exp(-25*{tb}))))*exp(-6*{tb})"
    hat = f"(random(0)*2-1)*exp(-40*{th})*0.18"
    clap = f"(random(0)*2-1)*exp(-20*{tc})*0.30"
    bass = f"sin(2*PI*{root}*{ratio}*t)*exp(-5*{th})*0.45"
    lead_hz = f"{root * 16}*{ratio}*{lead_ratio}"
    lead = f"(sin(2*PI*{lead_hz}*t)+0.5*sin(4*PI*{lead_hz}*t))*exp(-10*{t8})*0.35"
    pad = (
        f"(sin(2*PI*{root * 4}*t)+sin(2*PI*{root * 4 * third}*t)"
        f"+sin(2*PI*{root * 4 * 1.4983}*t))*0.05"
    )
    fade = f"min(1,({length}-t)/4)"
    # The mids and highs are what make the RGB waveform more than red: claps
    # and lead in the mids, hats in the highs, kick and bass in the lows.
    return (
        f"({kick}*(1-{in_break})*0.9"
        f"+{hat}*(1-{in_break})"
        f"+{clap}*gte({nbar},8)*(1-{in_break})"
        f"+{bass}*gte({nbar},8)"
        f"+{lead}*gte({nbar},4)"
        f"+{pad}*(0.6+0.8*{in_break}))*{fade}"
    )


def render(expression, length, path, tags):
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"aevalsrc='{expression}':s=44100:d={length}",
        "-ac", "1", "-sample_fmt", "s16",
    ]
    for name, value in tags.items():
        command += ["-metadata", f"{name}={value}"]
    command.append(path)
    subprocess.run(command, check=True)


def serato_text(value):
    return value.encode("utf-16-be")


def serato_field(tag, data):
    return tag.encode("ascii") + struct.pack(">I", len(data)) + data


def serato_track(stem, title, artist, album, genre, key, bpm, length):
    return serato_field(
        "otrk",
        serato_field("ttyp", serato_text("flac"))
        + serato_field("pfil", serato_text(f"Music/{stem}.flac"))
        + serato_field("tsng", serato_text(title))
        + serato_field("tart", serato_text(artist))
        + serato_field("talb", serato_text(album))
        + serato_field("tgen", serato_text(genre))
        + serato_field("tkey", serato_text(key))
        + serato_field("tbpm", serato_text(f"{bpm:.2f}"))
        + serato_field("tlen", serato_text(f"{length // 60:02d}:{length % 60:02d}")),
    )


# Two past sets in the stick's play history (.bitedj/history.sqlite), the way
# FsHistoryStore stores them: paths relative to the drive root, in play order.
HISTORY = {
    "2026-11-21": ["paper-satellites", "night-bus-home", "velvet-static", "low-tide-radio"],
    "2026-11-28": ["midnight-ferry", "glass-canyon", "copper-sun", "tidal-lock",
                   "sundown-protocol", "fog-lamps"],
}


def history_label(session):
    """How the History sidebar names a set: date, track count, total time."""
    lengths = {t[0]: t[7] for t in TRACKS}
    total = sum(lengths[stem] for stem in HISTORY[session])
    return f"{session} ({len(HISTORY[session])}) {total // 60}:{total % 60:02d}"


def write_history(path):
    import sqlite3

    if os.path.exists(path):
        os.remove(path)
    lengths = {t[0]: t[7] for t in TRACKS}
    db = sqlite3.connect(path)
    # Same DDL as kCreateTableDdl in src/library/dao/fshistorystore.cpp.
    db.execute(
        "CREATE TABLE IF NOT EXISTS history ("
        "session TEXT NOT NULL, position INTEGER NOT NULL, location TEXT NOT NULL, "
        "duration_seconds INTEGER, played_at TEXT, PRIMARY KEY (session, position))")
    for session, stems in HISTORY.items():
        for position, stem in enumerate(stems, start=1):
            db.execute("INSERT INTO history VALUES (?, ?, ?, ?, ?)",
                       (session, position, f"Music/{stem}.flac", lengths[stem],
                        f"{session}T22:{position * 4:02d}:00Z"))
    db.commit()
    db.close()


def anlz_section(fourcc, body):
    return fourcc + struct.pack(">II", 12, 12 + len(body)) + body


def anlz_beat_grid(bpm, length_ms):
    """A rekordbox PQTZ beat grid from 0 ms, four beats to the bar."""
    beat_ms = 60000.0 / bpm
    times = [round(i * beat_ms) for i in range(int(length_ms / beat_ms))]
    body = struct.pack(">III", 0, 0x80000, len(times))
    for i, time_ms in enumerate(times):
        body += struct.pack(">HHI", i % 4 + 1, round(bpm * 100), time_ms)
    return anlz_section(b"PQTZ", body)


def anlz_cue(hot_cue, time_ms, loop_ms=0, comment="", rgb=(0, 0, 0)):
    """One PCP2 entry (see rekordbox_anlz.ksy): type 1 is a cue, 2 a loop."""
    text = (comment + "\0").encode("utf-16-be") if comment else b""
    entry = b"PCP2" + struct.pack(">III", 0x10, 48 + len(text), hot_cue)
    entry += bytes([2 if loop_ms else 1]) + bytes(3) + struct.pack(">II", time_ms, loop_ms)
    entry += bytes(8) + struct.pack(">HH", 0, 0)
    entry += struct.pack(">I", len(text)) + text
    entry += bytes([0]) + bytes(rgb)
    return entry


def anlz_cue_list(hot, entries):
    return anlz_section(b"PCO2", struct.pack(">IH", 1 if hot else 0, len(entries)) + bytes(2)
                        + b"".join(entries))


def write_rekordbox_analysis(path, bpm, length):
    """What rekordbox would export for Midnight Ferry: its grid, four
    commented hot cues (one a saved loop) and two memory cues, all on bar
    lines of the demo track (bass in at bar 8, breakdown at 47, drop at 55)."""
    bar_ms = 4 * 60000.0 / bpm

    def at(bar):
        return round(bar * bar_ms)

    sections = [
        anlz_beat_grid(bpm, length * 1000),
        anlz_cue_list(True, [
            anlz_cue(1, at(8), comment="Bass in", rgb=(0x30, 0x5A, 0xFF)),
            anlz_cue(2, at(32), at(36), comment="4 bar loop", rgb=(0x10, 0xB4, 0x30)),
            anlz_cue(3, at(47), comment="Breakdown", rgb=(0xB4, 0x32, 0xFF)),
            anlz_cue(4, at(55), comment="DROP", rgb=(0xE6, 0x28, 0x28)),
        ]),
        anlz_cue_list(False, [
            anlz_cue(0, 0, comment="Mix in"),
            anlz_cue(0, at(96), comment="Mix out"),
        ]),
    ]
    data = b"".join(sections)
    header = b"PMAI" + struct.pack(">II", 0x1C, 0x1C + len(data))
    with open(path, "wb") as handle:
        handle.write(header.ljust(0x1C, b"\0") + data)


def main():
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "build/demo")
    os.makedirs(os.path.join(out, "anlz"), exist_ok=True)
    write_rekordbox_analysis(os.path.join(out, "anlz", "midnight-ferry.DAT"), 124, 214)
    root = os.path.join(out, DRIVE)
    for sub in ("Music", "Samples", "_Serato_/Subcrates", ".bitedj"):
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    write_history(os.path.join(root, ".bitedj", "history.sqlite"))

    jobs = []
    for stem, title, artist, album, genre, key, bpm, length in TRACKS:
        path = os.path.join(root, "Music", f"{stem}.flac")
        if not os.path.exists(path):
            tags = {"title": title, "artist": artist, "album": album, "genre": genre,
                    "initialkey": key, "bpm": str(bpm), "date": "2026"}
            jobs.append((track_expression(key, bpm, length), length, path, tags))
    for stem, expression, length in SAMPLES:
        path = os.path.join(root, "Samples", f"{stem}.flac")
        if not os.path.exists(path):
            jobs.append((expression, length, path, {"title": stem}))
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        for future in [pool.submit(render, *job) for job in jobs]:
            future.result()

    version = serato_field("vrsn", serato_text("2.0/Serato Scratch LIVE Database"))
    with open(os.path.join(root, "_Serato_", "database V2"), "wb") as database:
        database.write(version + b"".join(serato_track(*t) for t in TRACKS + [MISSING]))
    crate_version = serato_field("vrsn", serato_text("1.0/Serato ScratchLive Crate"))
    for name, stems in CRATES.items():
        with open(os.path.join(root, "_Serato_", "Subcrates", f"{name}.crate"), "wb") as crate:
            crate.write(crate_version + b"".join(
                serato_field("otrk", serato_field("ptrk", serato_text(f"Music/{s}.flac")))
                for s in stems))
    print(f"demo drive in {root}")


if __name__ == "__main__":
    main()
