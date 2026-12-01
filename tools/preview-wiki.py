#!/usr/bin/env python3
"""Serves the wiki checkout as a local website laid out like a GitHub wiki, so
pages can be checked in a browser before publishing.

Usage: preview-wiki.py [--port PORT] [--bind ADDR] [--open] [WIKI_DIR]

WIKI_DIR is the wiki checkout (default: ../bitedj-user-wiki next to this
repository, or $BITEDJ_WIKI). Open http://localhost:8000/wiki/Home (the
default port). Pages are rendered on every request, so saving a file and
reloading the browser shows the change.

Markdown is rendered with cmark-gfm, the GitHub Flavored Markdown renderer
GitHub itself is built on (Arch: cmark-gfm; Debian/Ubuntu: cmark-gfm; macOS:
brew install cmark-gfm). On top of that it handles what the GitHub wiki adds:
[[Page]] and [[Text|Page]] links, heading anchors, _Sidebar.md, _Footer.md, the
page list, and the "last edited" line taken from the wiki's git history.

It's a close approximation, not a pixel copy: GitHub's own stylesheet and HTML
sanitizer aren't available, so raw HTML in a page is passed through as is.
"""

import argparse
import glob
import html
import http.server
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WIKI = os.environ.get("BITEDJ_WIKI", os.path.join(HERE, "..", "..", "bitedj-user-wiki"))
SPECIAL = ("_Sidebar", "_Footer", "_Header")
MIME = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".svg": "image/svg+xml", ".webp": "image/webp", ".pdf": "application/pdf",
    ".mp4": "video/mp4", ".webm": "video/webm",
}


# --- Markdown ---------------------------------------------------------------

def page_name(filename):
    """'Hot-Cues,-Loops-and-Jumps.md' -> 'Hot-Cues,-Loops-and-Jumps'."""
    return os.path.splitext(os.path.basename(filename))[0]


def page_title(name):
    return name.replace("-", " ")


def list_pages(root):
    names = [page_name(p) for p in glob.glob(os.path.join(root, "*.md"))]
    return sorted((n for n in names if n not in SPECIAL), key=str.lower)


WIKILINK = re.compile(r"\[\[([^\]\n|]+?)(?:\|([^\]\n]+?))?\]\]")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CODE_SPAN = re.compile(r"(`+)(?:.+?)\1", re.S)


def wikilinks(text, pages):
    """Turns gollum's [[Page]] / [[Text|Page]] into HTML links, leaving code
    blocks and code spans alone. Links to pages that don't exist get the
    'absent' class, which GitHub shows in red."""
    lookup = {p.lower(): p for p in pages}

    def link(m):
        a, b = m.group(1).strip(), (m.group(2) or "").strip()
        text, target = (a, b) if b else (a, a)
        anchor = ""
        if "#" in target:
            target, anchor = target.split("#", 1)
            anchor = "#" + slugify(anchor)
        slug = target.strip().replace(" ", "-")
        found = lookup.get(slug.lower())
        cls = "internal present" if found or not slug else "internal absent"
        href = urllib.parse.quote(found or slug, safe=",-") + anchor
        return f'<a class="{cls}" href="{html.escape(href)}">{html.escape(text)}</a>'

    def outside_code_spans(chunk):
        out, pos = [], 0
        for m in CODE_SPAN.finditer(chunk):
            out.append(WIKILINK.sub(link, chunk[pos:m.start()]))
            out.append(m.group(0))
            pos = m.end()
        out.append(WIKILINK.sub(link, chunk[pos:]))
        return "".join(out)

    lines, out, buf, fence = text.split("\n"), [], [], None
    for line in lines:
        m = FENCE.match(line)
        if fence:
            out.append(line)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
        elif m:
            if buf:
                out.append(outside_code_spans("\n".join(buf)))
                buf = []
            out.append(line)
            fence = m.group(1)
        elif line.startswith(("    ", "\t")) and (not buf or not buf[-1].strip()):
            # Indented code block (only when it follows a blank line).
            if buf:
                out.append(outside_code_spans("\n".join(buf)))
                buf = []
            out.append(line)
        else:
            buf.append(line)
    if buf:
        out.append(outside_code_spans("\n".join(buf)))
    return "\n".join(out)


def slugify(text):
    """GitHub's heading anchor: lower case, punctuation dropped, spaces to dashes."""
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


HEADING = re.compile(r"<h([1-6])>(.*?)</h\1>", re.S)
OCTICON_LINK = ('<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">'
                '<path d="m7.775 3.275 1.25-1.25a3.5 3.5 0 1 1 4.95 4.95l-2.5 2.5a3.5 3.5 0 0 1-4.95 '
                '0 .751.751 0 0 1 .018-1.042.751.751 0 0 1 1.042-.018 1.998 1.998 0 0 0 2.83 0l2.5-2.5a2.002 '
                '2.002 0 0 0-2.83-2.83l-1.25 1.25a.751.751 0 0 1-1.042-.018.751.751 0 0 1-.018-1.042Zm-4.69 '
                '9.64a1.998 1.998 0 0 0 2.83 0l1.25-1.25a.751.751 0 0 1 1.042.018.751.751 0 0 1 .018 1.042l-1.25 '
                '1.25a3.5 3.5 0 1 1-4.95-4.95l2.5-2.5a3.5 3.5 0 0 1 4.95 0 .751.751 0 0 1-.018 1.042.751.751 0 0 '
                '1-1.042.018 1.998 1.998 0 0 0-2.83 0l-2.5 2.5a1.998 1.998 0 0 0 0 2.83Z"/></svg>')


def add_anchors(body):
    """Gives every heading an id and a hover link, numbering repeats like GitHub
    (#setup, #setup-1, ...). Returns the HTML and the [(level, text, id)] list."""
    seen, toc = {}, []

    def heading(m):
        level, inner = m.group(1), m.group(2)
        base = slugify(inner)
        n = seen.get(base, 0)
        seen[base] = n + 1
        slug = f"{base}-{n}" if n else base
        toc.append((int(level), html.unescape(re.sub(r"<[^>]+>", "", inner)).strip(), slug))
        return (f'<div class="markdown-heading"><h{level} id="{slug}" class="heading-element">'
                f'{inner}</h{level}><a class="anchor" aria-label="Permalink" href="#{slug}">'
                f'{OCTICON_LINK}</a></div>')

    return HEADING.sub(heading, body), toc


def render_markdown(text, pages):
    result = subprocess.run(
        ["cmark-gfm", "--unsafe", "--github-pre-lang",
         "-e", "table", "-e", "strikethrough", "-e", "autolink",
         "-e", "tagfilter", "-e", "tasklist", "-e", "footnotes"],
        input=wikilinks(text, pages), capture_output=True, text=True, check=True)
    return add_anchors(result.stdout)


# --- Page layout ------------------------------------------------------------

def git_last_edit(root, filename):
    try:
        out = subprocess.run(
            ["git", "-C", root, "log", "-1", "--format=%an%x00%ar%x00%aI", "--", filename],
            capture_output=True, text=True, timeout=5).stdout.strip()
        count = subprocess.run(
            ["git", "-C", root, "rev-list", "--count", "HEAD", "--", filename],
            capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    if not out:
        return '<span class="uncommitted">Not committed yet</span>'
    author, ago, iso = out.split("\0")
    n = int(count or 0)
    dirty = subprocess.run(["git", "-C", root, "status", "--porcelain", "--", filename],
                           capture_output=True, text=True).stdout.strip()
    note = ' · <span class="uncommitted">uncommitted changes</span>' if dirty else ""
    return (f'<strong>{html.escape(author)}</strong> edited this page '
            f'<time datetime="{iso}" title="{iso}">{html.escape(ago)}</time> · '
            f'{n} revision{"s" if n != 1 else ""}{note}')


def read(root, name):
    path = os.path.join(root, name + ".md")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return f.read()


def pages_box(root, pages, current, current_toc):
    items = []
    for p in pages:
        is_current = p == current
        if is_current:
            toc = current_toc
        else:
            text = read(root, p) or ""
            toc = [(len(m.group(1)), re.sub(r"[*_`]|\[\[|\]\]", "", m.group(2)).strip(), None)
                   for m in re.finditer(r"^(#{1,6})\s+(.+?)\s*#*\s*$", text, re.M)]
        sub = "".join(
            f'<li><a href="{urllib.parse.quote(p, safe=",-")}#{slug or slugify(t)}">{html.escape(t)}</a></li>'
            for level, t, slug in toc if level == 2)
        link = f'<a href="{urllib.parse.quote(p, safe=",-")}"{" aria-current=page" if is_current else ""}>{html.escape(page_title(p))}</a>'
        if sub:
            items.append(f'<li><details{" open" if is_current else ""}><summary>{link}</summary>'
                         f'<ul>{sub}</ul></details></li>')
        else:
            items.append(f'<li class="nosub">{link}</li>')
    return (f'<details class="box pages" open><summary class="box-title">Pages '
            f'<span class="counter">{len(pages)}</span></summary>'
            f'<ul class="page-list">{"".join(items)}</ul></details>')


def layout(root, name, title, body, pages, toc, meta):
    sidebar_md = read(root, "_Sidebar")
    footer_md = read(root, "_Footer")
    header_md = read(root, "_Header")
    sidebar = ""
    if sidebar_md is not None:
        sidebar = f'<div class="box custom-sidebar markdown-body">{render_markdown(sidebar_md, pages)[0]}</div>'
    footer = ""
    if footer_md is not None:
        footer = f'<div class="box wiki-footer markdown-body">{render_markdown(footer_md, pages)[0]}</div>'
    header = ""
    if header_md is not None:
        header = f'<div class="box wiki-header markdown-body">{render_markdown(header_md, pages)[0]}</div>'
    repo = html.escape(os.path.basename(os.path.normpath(root)))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · {repo} Wiki (preview)</title>
<style>{CSS}</style></head>
<body>
<header class="repo-header"><div class="container">
  <span class="repo-name">{repo}</span>
  <nav><a href="Home" class="tab selected">Wiki</a></nav>
  <span class="preview-badge">Local preview</span>
</div></header>
<main class="container">
  <div class="title-row"><h1 class="page-title">{html.escape(title)}</h1></div>
  <div class="meta">{meta}</div>
  <div class="layout">
    <div class="content">
      {header}
      <div class="markdown-body page-body">{body}</div>
      {footer}
    </div>
    <aside class="sidebar">
      {pages_box(root, pages, name, toc)}
      {sidebar}
    </aside>
  </div>
</main>
</body></html>"""


def not_found(root, name, pages):
    body = (f'<p>There is no page named <strong>{html.escape(name)}</strong> '
            f'(no file <code>{html.escape(name)}.md</code> in <code>{html.escape(root)}</code>).</p>'
            f'<p>On GitHub this link would offer to create the page.</p>')
    return layout(root, name, page_title(name), body, pages, [], "")


# --- Server -----------------------------------------------------------------

class Handler(http.server.BaseHTTPRequestHandler):
    root = "."

    def log_message(self, fmt, *args):
        sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    def send(self, status, body, ctype="text/html; charset=utf-8", headers=()):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def redirect(self, location):
        self.send(302, "", headers=[("Location", location)])

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if path in ("/", "/wiki", "/wiki/"):
            return self.redirect("/wiki/Home")
        if not path.startswith("/wiki/"):
            return self.send(404, "Not found", "text/plain")
        rel = path[len("/wiki/"):]
        root = os.path.realpath(self.root)
        pages = list_pages(root)

        if "/" in rel or os.path.splitext(rel)[1].lower() in MIME:
            # A file such as images/foo.png.
            file = os.path.realpath(os.path.join(root, rel))
            if not file.startswith(root + os.sep) or not os.path.isfile(file) \
                    or os.sep + "." in file[len(root):]:
                return self.send(404, "Not found", "text/plain")
            ctype = MIME.get(os.path.splitext(file)[1].lower(), "application/octet-stream")
            with open(file, "rb") as f:
                return self.send(200, f.read(), ctype)

        name = rel[:-3] if rel.endswith(".md") else rel
        # GitHub matches page names without regard to case or spaces vs dashes.
        match = {p.lower(): p for p in pages}.get(name.replace(" ", "-").lower())
        if match and match != name:
            return self.redirect("/wiki/" + urllib.parse.quote(match, safe=",-"))
        if not match:
            return self.send(404, not_found(root, name, pages))
        try:
            body, toc = render_markdown(read(root, match), pages)
        except subprocess.CalledProcessError as e:
            return self.send(500, f"cmark-gfm failed:\n{e.stderr}", "text/plain; charset=utf-8")
        meta = git_last_edit(root, match + ".md")
        self.send(200, layout(root, match, page_title(match), body, pages, toc, meta))


def main():
    parser = argparse.ArgumentParser(
        description="Serve the wiki checkout as a GitHub-style wiki on localhost.",
        epilog="See the top of this file for details.")
    parser.add_argument("wiki_dir", nargs="?", default=DEFAULT_WIKI,
                        help="the wiki checkout (default: %(default)s)")
    parser.add_argument("--port", type=int, default=8000, help="port to listen on (default: 8000)")
    parser.add_argument("--bind", default="127.0.0.1",
                        help="address to listen on (default: 127.0.0.1; 0.0.0.0 for the whole network)")
    parser.add_argument("--open", action="store_true", help="open the Home page in a browser")
    args = parser.parse_args()

    root = os.path.normpath(args.wiki_dir)
    if not os.path.isdir(root):
        sys.exit(f"no wiki checkout at {root} (pass its path)")
    if not shutil.which("cmark-gfm"):
        sys.exit("cmark-gfm not found; install it (Arch/Debian/Ubuntu package cmark-gfm, "
                 "or brew install cmark-gfm)")

    Handler.root = root
    server = http.server.ThreadingHTTPServer((args.bind, args.port), Handler)
    host = "localhost" if args.bind in ("127.0.0.1", "0.0.0.0", "::") else args.bind
    url = f"http://{host}:{server.server_address[1]}/wiki/Home"
    print(f"Serving {root} at {url}  (Ctrl+C to stop)")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


# --- Styles -----------------------------------------------------------------
# Modelled on GitHub's light and dark themes and github-markdown-css.

CSS = """
:root {
  --bg: #ffffff; --bg-muted: #f6f8fa; --bg-header: #f6f8fa; --fg: #1f2328; --fg-muted: #59636e;
  --border: #d1d9e0; --border-muted: #d1d9e0b3; --accent: #0969da; --danger: #d1242f;
  --attention: #9a6700; --code-bg: #818b981f; --tab-active: #fd8c73; --row-alt: #f6f8fa;
  --mark: #fff8c5;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0d1117; --bg-muted: #151b23; --bg-header: #010409; --fg: #f0f6fc; --fg-muted: #9198a1;
    --border: #3d444d; --border-muted: #3d444db3; --accent: #4493f8; --danger: #f85149;
    --attention: #d29922; --code-bg: #656c7633; --tab-active: #f78166; --row-alt: #151b23;
    --mark: #bb800926;
    color-scheme: dark;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--fg);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif,
        "Apple Color Emoji", "Segoe UI Emoji";
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.container { max-width: 1280px; margin: 0 auto; padding: 0 32px; }
@media (max-width: 767px) { .container { padding: 0 16px; } }

.repo-header { background: var(--bg-header); border-bottom: 1px solid var(--border); }
.repo-header .container { display: flex; align-items: center; gap: 16px; height: 56px; }
.repo-name { font-size: 16px; font-weight: 600; }
.repo-header nav { align-self: stretch; display: flex; }
.tab { display: flex; align-items: center; padding: 0 8px; color: var(--fg); border-bottom: 2px solid transparent; }
.tab.selected { border-bottom-color: var(--tab-active); font-weight: 600; }
.tab:hover { text-decoration: none; }
.preview-badge {
  margin-left: auto; font-size: 12px; font-weight: 500; color: var(--attention);
  border: 1px solid currentColor; border-radius: 2em; padding: 0 8px;
}

.title-row { padding-top: 24px; }
.page-title { font-size: 32px; font-weight: 400; margin: 0; line-height: 1.25; word-wrap: break-word; }
.meta { color: var(--fg-muted); padding: 4px 0 16px; border-bottom: 1px solid var(--border); margin-bottom: 24px; }
.meta strong { color: var(--fg-muted); }
.uncommitted { color: var(--attention); }

.layout { display: flex; gap: 24px; align-items: flex-start; padding-bottom: 48px; }
.content { flex: 1; min-width: 0; }
.sidebar { width: 296px; flex-shrink: 0; display: flex; flex-direction: column; gap: 16px; }
@media (max-width: 1011px) {
  .layout { flex-direction: column; align-items: stretch; }
  .sidebar { width: 100%; }
}

.box { border: 1px solid var(--border); border-radius: 6px; padding: 16px; }
.wiki-header, .wiki-footer { background: var(--bg-muted); margin: 24px 0 0; }
.wiki-header { margin: 0 0 24px; }
.pages { padding: 0; }
.box-title { padding: 16px; font-weight: 600; cursor: pointer; list-style-position: inside; }
.counter {
  display: inline-block; min-width: 20px; padding: 0 6px; margin-left: 4px; font-size: 12px; font-weight: 500;
  line-height: 18px; text-align: center; border-radius: 2em; background: var(--code-bg);
}
.page-list { list-style: none; margin: 0; padding: 0 16px 8px; max-height: 60vh; overflow: auto; }
.page-list > li { padding: 4px 0; border-top: 1px solid var(--border-muted); }
.page-list summary { cursor: pointer; padding: 2px 0; }
.page-list li.nosub { padding-left: 16px; }
.page-list a { font-weight: 600; }
.page-list a[aria-current] { color: var(--fg); }
.page-list ul { list-style: none; padding: 0 0 4px 28px; margin: 0; }
.page-list ul a { font-weight: 400; display: block; padding: 2px 0; }

/* --- Rendered Markdown, after github-markdown-css --- */
.markdown-body { font-size: 16px; line-height: 1.5; word-wrap: break-word; }
.custom-sidebar.markdown-body, .wiki-footer.markdown-body, .wiki-header.markdown-body { font-size: 14px; }
.markdown-body > *:first-child { margin-top: 0 !important; }
.markdown-body > *:last-child { margin-bottom: 0 !important; }
.markdown-body p, .markdown-body blockquote, .markdown-body ul, .markdown-body ol, .markdown-body dl,
.markdown-body table, .markdown-body pre, .markdown-body details { margin-top: 0; margin-bottom: 16px; }
.markdown-heading { position: relative; }
.markdown-body h1, .markdown-body h2, .markdown-body h3, .markdown-body h4, .markdown-body h5, .markdown-body h6 {
  margin-top: 24px; margin-bottom: 16px; font-weight: 600; line-height: 1.25;
}
.markdown-body h1 { font-size: 2em; padding-bottom: .3em; border-bottom: 1px solid var(--border-muted); }
.markdown-body h2 { font-size: 1.5em; padding-bottom: .3em; border-bottom: 1px solid var(--border-muted); }
.markdown-body h3 { font-size: 1.25em; }
.markdown-body h4 { font-size: 1em; }
.markdown-body h5 { font-size: .875em; }
.markdown-body h6 { font-size: .85em; color: var(--fg-muted); }
.markdown-body .anchor {
  position: absolute; top: 50%; left: -28px; transform: translateY(-50%); display: flex; padding: 4px;
  opacity: 0; color: var(--fg);
}
.markdown-body .anchor svg { fill: currentColor; }
.markdown-heading:hover .anchor, .markdown-body .anchor:focus { opacity: 1; }
.markdown-body ul, .markdown-body ol { padding-left: 2em; }
.markdown-body li + li { margin-top: .25em; }
.markdown-body li > p { margin-top: 16px; }
.markdown-body ul ul, .markdown-body ul ol, .markdown-body ol ol, .markdown-body ol ul { margin-top: 0; margin-bottom: 0; }
.markdown-body li.task-list-item { list-style-type: none; }
.markdown-body .task-list-item input { margin: 0 .2em .25em -1.4em; vertical-align: middle; }
.markdown-body blockquote { margin-left: 0; margin-right: 0; padding: 0 1em; color: var(--fg-muted); border-left: .25em solid var(--border); }
.markdown-body hr { height: .25em; padding: 0; margin: 24px 0; background: var(--border); border: 0; }
.markdown-body img { max-width: 100%; box-sizing: content-box; }
.markdown-body code, .markdown-body tt {
  padding: .2em .4em; margin: 0; font-size: 85%; white-space: break-spaces; background: var(--code-bg); border-radius: 6px;
  font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace;
}
.markdown-body pre {
  padding: 16px; overflow: auto; font-size: 85%; line-height: 1.45; background: var(--bg-muted); border-radius: 6px;
}
.markdown-body pre code { padding: 0; font-size: 100%; background: transparent; white-space: pre; border-radius: 0; }
.markdown-body table { display: block; width: max-content; max-width: 100%; overflow: auto; border-spacing: 0; border-collapse: collapse; }
.markdown-body table th { font-weight: 600; }
.markdown-body table th, .markdown-body table td { padding: 6px 13px; border: 1px solid var(--border); }
.markdown-body table tr { background: var(--bg); border-top: 1px solid var(--border-muted); }
.markdown-body table tr:nth-child(2n) { background: var(--row-alt); }
.markdown-body table img { background: transparent; }
.markdown-body mark { background: var(--mark); color: inherit; }
.markdown-body kbd {
  display: inline-block; padding: 3px 5px; font: 11px ui-monospace, SFMono-Regular, Menlo, monospace; line-height: 10px;
  vertical-align: middle; background: var(--bg-muted); border: 1px solid var(--border); border-radius: 6px;
  box-shadow: inset 0 -1px 0 var(--border);
}
.markdown-body a.internal.absent { color: var(--danger); }
.markdown-body .footnotes { font-size: 12px; color: var(--fg-muted); border-top: 1px solid var(--border); }
.markdown-body :target { scroll-margin-top: 16px; }
"""

if __name__ == "__main__":
    main()
