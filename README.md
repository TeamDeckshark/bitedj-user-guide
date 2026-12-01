# BiteDJ User Guide

This repository exists to host the **BiteDJ User Guide**, which lives in this repository's [GitHub wiki](../../wiki). There's no application code here. BiteDJ itself is at [TeamDeckshark/bitedj](https://github.com/TeamDeckshark/bitedj).

**Looking for help using BiteDJ? → [Open the user guide](../../wiki).**

## How it's set up

A GitHub wiki is its own git repository (`<this repo>.wiki.git`), separate from the repository it's attached to. The two halves of this project are split along that line:

| Repository | Contents |
| --- | --- |
| **The wiki** (`bitedj-user-wiki`, published to `<this repo>.wiki.git`) | Only what the wiki renders: one Markdown file per page, `_Sidebar.md`, `_Footer.md`, and the annotated screenshots in `images/`. |
| **This repository** | Everything else: this README and the tooling in `tools/` that captures, annotates, checks and publishes the guide. |

Both checkouts are expected to sit next to each other, with BiteDJ's source alongside them:

```
deckshark/
├── bitedj-user-wiki/              the wiki pages and images
├── bitedj-user-wiki-placeholder/  this repository
└── deckshark-mixxx/               BiteDJ source, for taking screenshots
```

Each script takes options to point elsewhere (run it with `--help`).

## Editing a page

Edit the Markdown in `bitedj-user-wiki/`, or edit it on GitHub through the wiki's web editor. Pages link to each other with `[[Page Name]]` and show images as `![description](images/<name>.png)`. Then check the links:

```sh
tools/check-links.py
```

To see the pages the way GitHub will show them, run a local preview and open <http://localhost:8000/wiki/Home>:

```sh
tools/preview-wiki.py          # --open to launch a browser, --port to change the port
```

It lays the wiki out like GitHub does, with the page list, `_Sidebar.md`, `_Footer.md`, heading anchors and `[[Page]]` links, and renders the Markdown with `cmark-gfm`, the same renderer GitHub uses (install the `cmark-gfm` package). Pages are re-read on every request, so save a file and reload the browser. A link to a page that doesn't exist shows in red.

## Screenshots

Every screenshot in the guide is a real BiteDJ screen, captured automatically, so they can all be regenerated when the UI changes.

| File | Purpose |
| --- | --- |
| `tools/screenshots/make_demo_drive.py` | Builds a demo USB stick: 12 synthesized tracks by fictional artists, a Serato library with crates, a rekordbox analysis file, play history and sampler one-shots. Needs `ffmpeg`. |
| `tools/screenshots/capture.py` | Boots BiteDJ headless at the unit's 800×480 with BiteDJ's own screenshot runner (`bitedj-visual-test`), drives it through each scenario, and saves the raw grabs to `tools/screenshots/raw/`. |
| `tools/screenshots/fake_midi_port.c` | A dummy ALSA MIDI port named "DDJ-FLX4", so the Device settings page has a controller to show. Built automatically; needs the ALSA headers. |
| `tools/screenshots/annotations.json` | The numbered callouts for every image: boxes in raw-screenshot pixels, plus optional crop and zoom. |
| `tools/screenshots/annotate.py` | Draws the callouts and writes the finished images into the wiki's `images/`. Needs `rsvg-convert` (librsvg). |
| `tools/screenshots/raw/hardware_mako*.png` | Product renders of the Deckshark Mako, used on the hardware page. |

To regenerate everything:

```sh
# 1. Build BiteDJ's screenshot runner
make -C ../deckshark-mixxx/build bitedj-visual-test

# 2. Capture raw screenshots (about 10 minutes; all scenarios, or --only NAME ...)
tools/screenshots/capture.py

# 3. Draw the callouts into ../bitedj-user-wiki/images/
tools/screenshots/annotate.py
```

Look through `tools/screenshots/raw/` after a capture: the runner records whatever is on screen. If a screen's layout changed, update its boxes in `annotations.json` and check that the numbered list on the wiki page still matches.

Known limits of the headless capture: the Audio settings page shows the host computer's sound card, and the Serato track list shows 0:00 in the TIME column (folder views show real times).

## Publishing

1. Enable the wiki in this repository's GitHub settings, and create any one page in the browser. That creates the wiki repository.
2. Commit your changes in `bitedj-user-wiki/`, then push them to the wiki:

   ```sh
   tools/deploy-wiki.sh git@github.com:<owner>/<this repo>.wiki.git
   ```

   The script pushes the wiki checkout's `main` branch to the wiki's `master` branch (the one GitHub renders). It refuses to run with uncommitted changes, and asks before replacing the wiki's current contents.

## License

The guide documents BiteDJ, which is based on [Mixxx](https://mixxx.org) and licensed under the GNU GPL v2.0.
