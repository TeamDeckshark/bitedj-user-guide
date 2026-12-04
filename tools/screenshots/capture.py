#!/usr/bin/env python3
"""Takes the raw screenshots for the user guide.

Drives BiteDJ's own headless screenshot runner (`bitedj-visual-test`, built
from the bitedj tree) through the scenarios below. Each scenario boots
the whole app offscreen at the unit's 800x480, mounts the demo USB stick from
make_demo_drive.py, and grabs the window at every `snapshot` step. The grabs
land in raw/<name>.png; annotate.py turns them into the images the wiki shows.

Usage:
    capture.py [--bitedj DIR] [--only NAME ...]

    --bitedj  the bitedj checkout, with bitedj-visual-test built in
              DIR/build (default: ../../../bitedj next to this repo,
              or $BITEDJ_SRC)
    --only    run just these scenarios (by name)

The runner only "passes" against golden images; here it is always run with
--update, so a run never fails on a changed screen — look at what it took.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time

import make_demo_drive as demo_drive

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
RAW = os.path.join(HERE, "raw")
DEMO = os.path.join(BUILD, "demo")
DRIVE = "DJ-USB"
MEDIA = f"/media/{DRIVE}"


def tap(control):
    """A momentary button press: set, then release."""
    return [{"set": control, "value": 1}, {"set": control, "value": 0}]


def wait(ms):
    return {"wait": ms}


def snap(name):
    return {"snapshot": name}


def drive_files(root, name=None):
    files = {}
    for dirpath, _dirs, names in os.walk(root):
        for entry in sorted(names):
            full = os.path.join(dirpath, entry)
            files[os.path.relpath(full, root)] = full
    return {name or os.path.basename(root): files}


def load(group, path):
    return [{"load": f"{MEDIA}/{path}", "group": group},
            {"waitFor": f"{group},track_loaded", "value": 1}]


def hotcue(group, slot, position):
    return [{"set": f"{group},playposition", "value": position}, wait(150),
            *tap(f"{group},hotcue_{slot}_set")]


def two_deck_setup(play=True):
    """Deck 1 on Midnight Ferry (Am, 124) with cues set and playing, deck 2 on
    Night Bus Home (Dm, 123) cued at the start."""
    steps = [
        *load("[Channel1]", "Music/midnight-ferry.flac"),
        *load("[Channel2]", "Music/night-bus-home.flac"),
        {"waitForAnalysis": True},
        *hotcue("[Channel1]", 1, 0.072),
        *hotcue("[Channel1]", 2, 0.29),
        *hotcue("[Channel1]", 3, 0.425),
        *hotcue("[Channel1]", 4, 0.497),
        *hotcue("[Channel1]", 17, 0.0),
        *hotcue("[Channel1]", 18, 0.868),
        *hotcue("[Channel2]", 1, 0.12),
        *hotcue("[Channel2]", 2, 0.40),
        {"set": "[Channel1],playposition", "value": 0.27},
        {"set": "[Channel2],playposition", "value": 0.0},
        {"set": "[Channel1],volume", "value": 1.0},
        {"set": "[Channel2],volume", "value": 0.0},
        {"set": "[Master],crossfader", "value": -1.0},
    ]
    if play:
        steps.append({"set": "[Channel1],play", "value": 1})
    return steps


def scenarios():
    demo = drive_files(os.path.join(DEMO, DRIVE))
    # Deck 1's track counts as rekordbox-analysed: its grid and key come from
    # the ANLZ file make_demo_drive.py writes (GRID shows RB for it).
    rb_deck1 = [{"file": f"{MEDIA}/Music/midnight-ferry.flac", "key": "8A",
                 "anlz": os.path.join(DEMO, "anlz", "midnight-ferry.DAT")}]
    yield "main", {
        "description": "Two decks, the demo stick, every page.",
        "drives": demo,
        "rekordbox": rb_deck1,
        "config": {"[Library],key_match": "2", "[BiteDJ],load_into_playing": "1"},
        "steps": [
            *two_deck_setup(),
            {"set": "[Tab],overview", "value": 1},
            wait(2500), snap("play"),
            {"set": "[Skin],cue_deck1", "value": 1}, wait(500), snap("play_cues_hot"),
            {"set": "[Skin],cue_bank", "value": 1}, wait(500), snap("play_cues_memory"),
            {"set": "[Skin],cue_bank", "value": 0},
            {"set": "[Skin],jump_deck2", "value": 1}, wait(500), snap("play_jumps"),
            {"set": "[Skin],cue_close", "value": 1},
            # Effects step in reverse alphabetical order: Echo is the 15th.
            *[step for _ in range(15)
              for step in tap("[EffectRack1_EffectUnit1_Effect1],next_effect")],
            {"set": "[EffectRack1_EffectUnit1],group_[Channel1]_enable", "value": 1},
            {"set": "[EffectRack1_EffectUnit1],mix", "value": 0.6},
            wait(600), snap("play_fx"),
            *tap("[Channel2],pitch_up_1"),
            {"set": "[FxPanel],key", "value": 1}, wait(500), snap("play_key"),
            *tap("[Channel2],reset_key"),
            {"set": "[FxPanel],grid", "value": 1},
            {"set": "[Skin],grid_deck1", "value": 1}, wait(500), snap("play_grid_rb"),
            {"set": "[Skin],grid_deck2", "value": 1}, wait(500), snap("play_grid_bite"),
            {"set": "[FxPanel],fx", "value": 1},
            # Last on Play: the loop stays drawn on the waveform once exited.
            {"set": "[Skin],loop_deck1", "value": 1},
            *tap("[Channel1],beatloop_pad5_toggle"),
            wait(600), snap("play_loops"),
            *tap("[Channel1],beatloop_pad5_toggle"),
            {"set": "[Skin],cue_close", "value": 1},
            # Browse
            {"set": "[Tab],library", "value": 1},
            {"sidebar": ["Serato", MEDIA], "expand": True, "timeout": 30000},
            wait(800), snap("browse_sidebar"),
            {"sidebar": ["Serato", MEDIA, "All Tracks"], "timeout": 30000},
            wait(1500), snap("browse_tracks"),
            {"selectRow": "Glass Canyon"},
            {"set": "[Skin],show_related", "value": 1},
            wait(600), snap("browse_related"),
            {"click": "RelatedSearchChip", "text": "KEY"},
            wait(1000), snap("browse_related_key"),
            {"click": "RelatedSearchChip", "text": "KEY"},
            {"set": "[Skin],show_related", "value": 0},
            {"sidebar": ["Serato", MEDIA, "Peak Time"], "timeout": 30000},
            wait(1200), snap("browse_crate"),
            {"sidebar": ["Computer", "Removable Devices", DRIVE, "Music"], "timeout": 30000},
            wait(2500), snap("browse_folder"),
            # Sampler
            {"set": "[Tab],samplers", "value": 1},
            *[step for i, name in enumerate(
                ["Horn Stab", "Riser", "Sub Drop", "Laser Zap", "Snare Roll", "Vocal Hey",
                 "Clap", "Siren", "Rewind"], 1)
              for step in load(f"[Sampler{i}]", f"Samples/{name}.flac")],
            wait(800), snap("sampler"),
            # Levels
            {"set": "[Tab],levels", "value": 1}, wait(500), snap("levels"),
            # Settings
            {"set": "[Tab],settings", "value": 1},
            {"set": "[SettingsTab],general", "value": 1}, wait(500), snap("settings_general"),
            {"set": "[SettingsTab],columns", "value": 1}, wait(500), snap("settings_library"),
            {"set": "[SettingsTab],audio", "value": 1}, wait(500), snap("settings_audio"),
        ],
    }
    yield "notify", {
        "description": "The On Air load gate asking on the notification strip.",
        "drives": demo,
        "config": {"[BiteDJ],load_into_playing": "1"},
        "steps": [
            *load("[Channel1]", "Music/midnight-ferry.flac"),
            {"waitForAnalysis": True},
            {"set": "[Channel1],volume", "value": 1.0},
            {"set": "[Channel1],play", "value": 1},
            {"set": "[BiteDJ],load_into_playing", "value": 1},
            {"set": "[Tab],library", "value": 1},
            {"sidebar": ["Computer", "Removable Devices", DRIVE, "Music"], "timeout": 30000},
            wait(2500),
            {"selectRow": "Tidal Lock"},
            {"load": f"{MEDIA}/Music/tidal-lock.flac", "group": "[Channel1]"},
            wait(300), snap("notify_load_gate_a"),
            wait(700), snap("notify_load_gate"),
        ],
    }
    yield "device", {
        "description": "Settings -> Device with a controller plugged in.",
        "drives": demo,
        "fake_midi": "DDJ-FLX4",
        "steps": [
            wait(2000),
            {"set": "[Tab],settings", "value": 1},
            {"set": "[SettingsTab],midi", "value": 1}, wait(1500), snap("settings_device"),
            {"click": "ControllerRow", "text": ""}, wait(800), snap("settings_device_staged"),
        ],
    }
    # The controller's channel fader for deck 1 sits at 3/4 while BiteDJ's
    # deck 1 volume is at zero, so soft takeover ignores it and shows the
    # "MOVE CONTROL TO SYNC" strip.
    yield "takeover", {
        "description": "The soft-takeover strip over the top bar.",
        "drives": demo,
        "rekordbox": rb_deck1,
        "fake_midi": ["DDJ-FLX4", "--fader", "96"],
        "config": {"[Controller],DDJ-FLX4_MIDI_1": "1",
                   "[ControllerPreset],DDJ-FLX4_MIDI_1": "Pioneer-DDJ-FLX4.midi.xml"},
        "steps": [
            *two_deck_setup(),
            {"set": "[Channel1],volume", "value": 0},
            {"set": "[Tab],overview", "value": 1},
            {"waitFor": "[SoftTakeover],active", "value": 1, "timeout": 30000},
            wait(1000), snap("play_takeover"),
        ],
    }
    backup = {"BACKUP": {"Music/velvet-static.flac":
                         os.path.join(DEMO, DRIVE, "Music/velvet-static.flac")}}
    yield "system", {
        "description": "Settings -> System with two sticks, recording, eject, power, reset.",
        "drives": {**demo, **backup},
        "steps": [
            *load("[Channel1]", "Music/midnight-ferry.flac"),
            {"set": "[Tab],settings", "value": 1},
            {"set": "[SettingsTab],system", "value": 1},
            {"waitFor": "[System],usb_count", "value": 2},
            wait(800), snap("settings_system"),
            {"click": "UsbRecordButton", "text": ""}, wait(1500),
            snap("settings_system_recording"),
            # The strip's "Recording to ..." clears after 5 s, uncovering the
            # red dot on the SETTINGS tab.
            {"set": "[Tab],overview", "value": 1}, wait(6500), snap("play_recording"),
            {"set": "[Tab],settings", "value": 1}, wait(300),
            {"click": "UsbRecordButton", "text": ""}, wait(1500),
            {"click": "UsbEjectButton", "text": ""}, wait(300),
            snap("settings_system_eject_confirm"), wait(4000),
            {"set": "[System],shutdown_arm", "value": 1}, wait(400),
            snap("settings_system_power_confirm"),
            {"set": "[System],shutdown_arm", "value": 0},
            {"set": "[System],factory_reset_arm", "value": 1}, wait(400),
            snap("settings_system_reset_confirm"),
            {"set": "[System],factory_reset_arm", "value": 0},
        ],
    }
    yield "daymode", {
        "description": "Day (high-contrast) screen mode.",
        "drives": demo,
        "rekordbox": rb_deck1,
        "config": {"[BiteDJ],high_contrast": "1"},
        "steps": [
            *two_deck_setup(),
            {"set": "[Tab],overview", "value": 1}, wait(2500), snap("day_play"),
            {"set": "[Tab],library", "value": 1},
            {"sidebar": ["Serato", MEDIA, "All Tracks"], "timeout": 30000},
            wait(1500), snap("day_browse"),
        ],
    }
    yield "fourdecks", {
        "description": "Four decks on a two-deck controller.",
        "drives": demo,
        "config": {"[BiteDJ],four_decks": "1"},
        "steps": [
            *load("[Channel1]", "Music/midnight-ferry.flac"),
            *load("[Channel2]", "Music/night-bus-home.flac"),
            *load("[Channel3]", "Music/tidal-lock.flac"),
            *load("[Channel4]", "Music/paper-satellites.flac"),
            {"waitForAnalysis": True},
            {"set": "[Channel1],playposition", "value": 0.3},
            {"set": "[Channel3],playposition", "value": 0.1},
            {"set": "[Channel1],play", "value": 1},
            {"set": "[Tab],overview", "value": 1}, wait(2500), snap("four_play"),
            *tap("[BiteDJ],deck_left_next"),
            {"waitFor": "[BiteDJ],deck_left", "value": 3},
            wait(1000), snap("four_play_left3"),
            {"set": "[Tab],settings", "value": 1},
            {"set": "[SettingsTab],general", "value": 1}, wait(500), snap("four_settings"),
        ],
    }
    yield "vertical", {
        "description": "Vertical waveforms.",
        "drives": demo,
        "config": {"[BiteDJ],vertical_waveforms": "1"},
        "steps": [
            *two_deck_setup(),
            {"set": "[Tab],overview", "value": 1}, wait(2500), snap("play_vertical"),
        ],
    }
    visual = os.path.join(SRC, "src/test/visual")
    yield "history", {
        "description": "History sets stored on the stick.",
        "drives": demo,
        "steps": [
            wait(2000),
            {"set": "[Tab],library", "value": 1},
            {"sidebar": ["History", DRIVE], "expand": True, "timeout": 30000},
            wait(3000), snap("browse_history_sidebar"),
            {"sidebar": ["History", DRIVE, demo_drive.history_label("2026-11-21")],
             "timeout": 30000},
            wait(5000), snap("browse_history_set"),
        ],
    }
    yield "rekordbox", {
        "description": "A rekordbox stick whose cues carry comments.",
        "drives": {"REKORDBOX": {
            "PIONEER/rekordbox/export.pdb": f"{visual}/drives/rekordbox/annotated.pdb",
            "PIONEER/USBANLZ/P000/00000001/ANLZ0000.DAT": f"{visual}/anlz/annotated_cues.DAT",
            "Contents/Kalo/Cues/Annotated.wav": f"{visual}/../sine-30.wav"}},
        "steps": [
            wait(2000),
            {"set": "[Tab],library", "value": 1},
            {"sidebar": ["Rekordbox", "REKORDBOX"], "expand": True, "timeout": 30000},
            wait(800), snap("browse_rekordbox_sidebar"),
            {"sidebar": ["Rekordbox", "REKORDBOX", "Cues"], "timeout": 30000},
            wait(1000),
            {"selectRow": "Annotated"},
            {"loadSelected": "[Channel1]"},
            {"waitFor": "[Channel1],track_loaded", "value": 1},
            {"waitFor": "[Channel1],hotcue_1_status", "value": 1},
            {"waitForAnalysis": True},
            wait(1500),
            {"set": "[Tab],overview", "value": 1},
            {"set": "[Skin],cue_deck1", "value": 1},
            {"set": "[Channel1],playposition", "value": 0.2833},
            wait(1000), snap("play_cues_rekordbox"),
        ],
    }


def run(name, scenario, runner, log):
    fake_midi = scenario.pop("fake_midi", None)
    scenario.setdefault("size", [800, 480])
    # The unit's mixxx.cfg hides the iTunes library; the runner starts
    # from Mixxx's defaults, which show it.
    scenario.setdefault("config", {}).setdefault("[Library],ShowITunesLibrary", "0")
    path = os.path.join(BUILD, "scenarios", f"{name}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        json.dump(scenario, handle, indent=2)
    helper = None
    if fake_midi:
        args = [fake_midi] if isinstance(fake_midi, str) else list(fake_midi)
        helper = subprocess.Popen([os.path.join(BUILD, "fake_midi_port"), *args])
        time.sleep(0.5)
    try:
        result = subprocess.run(
            [runner, "--update", "--out", os.path.join(BUILD, "out"), path],
            stdout=log, stderr=subprocess.STDOUT, timeout=600)
    finally:
        if helper:
            helper.send_signal(signal.SIGTERM)
            helper.wait()
    snaps = [s["snapshot"] for s in scenario["steps"] if "snapshot" in s]
    golden = os.path.join(BUILD, "scenarios", "golden")
    taken = []
    for snapshot in snaps:
        source = os.path.join(golden, f"{snapshot}.png")
        if os.path.exists(source):
            shutil.copyfile(source, os.path.join(RAW, f"{snapshot}.png"))
            taken.append(snapshot)
    missing = sorted(set(snaps) - set(taken))
    status = "ok" if result.returncode == 0 and not missing else f"exit {result.returncode}"
    print(f"{name}: {status}, {len(taken)}/{len(snaps)} snapshots"
          + (f", missing {', '.join(missing)}" if missing else ""))
    return not missing


def main():
    global SRC
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default_src = os.environ.get(
        "BITEDJ_SRC", os.path.normpath(os.path.join(HERE, "../../../bitedj")))
    parser.add_argument("--bitedj", metavar="DIR", default=default_src)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    SRC = os.path.abspath(args.bitedj)
    runner = os.path.join(SRC, "build", "bitedj-visual-test")
    if not os.access(runner, os.X_OK):
        sys.exit(f"{runner} not found: build it with `make -C {SRC}/build bitedj-visual-test`")

    subprocess.run([sys.executable, os.path.join(HERE, "make_demo_drive.py"), DEMO], check=True)
    helper_src = os.path.join(HERE, "fake_midi_port.c")
    subprocess.run(["cc", "-O2", "-o", os.path.join(BUILD, "fake_midi_port"), helper_src,
                    "-lasound"], check=True)
    os.makedirs(RAW, exist_ok=True)
    ok = True
    with open(os.path.join(BUILD, "capture.log"), "w") as log:
        for name, scenario in scenarios():
            if args.only and name not in args.only:
                continue
            ok &= run(name, scenario, runner, log)
    sys.exit(0 if ok else 1)


SRC = ""

if __name__ == "__main__":
    main()
