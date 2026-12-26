"""Render the public guide library from the same sources reviewed with the chart."""
import json
import posixpath
import re
import shutil
import sys
from html import escape
from itertools import groupby
from pathlib import Path
from urllib.parse import urlsplit

from markdown_it import MarkdownIt

from diagrams import diagram
from pages import PAGES
from validate import validate

DOCS = Path("docs")
REPO = "https://github.com/ZarinLab/shieldwarden/"
HOME = (DOCS / "index.html").read_text()
SLUGS = {page.source: slug for slug, page in PAGES.items()}
SLUGS["README.md"] = ""
EXAMPLES = {
    "base-site-values": "values.yaml",
    "envoy-gateway-resources": "envoy-gateway.yaml",
    "private-learning": "platform.yaml",
    "encrypted-history": "backup.yaml",
    "tuning-dashboard": "tuning.yaml",
    "custom-integration": "site.yaml",
}
MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table")


def destination(source, url):
    path, sep, anchor = url.partition("#")
    prefix = REPO + "blob/main/"
    if path == REPO + "tree/main/examples":
        return "../examples/"
    if path.startswith(prefix):
        target = path[len(prefix):]
    elif not path or urlsplit(path).scheme:
        return url
    else:
        target = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    for key, filename in EXAMPLES.items():
        if target == "examples/" + filename:
            return "../examples/#" + key
    if target == "images/NOTICE":
        return "../#notices"
    if target in SLUGS:
        slug = SLUGS[target]
        return "../" + (slug + "/" if slug else "") + sep + anchor
    if target.endswith(".md") or not Path(target).is_file():
        raise ValueError(f"Missing guide or source file: {target}")
    return REPO + "blob/main/" + target + sep + anchor


def render(slug, guide):
    text = Path(guide.source).read_text()
    text = re.sub(r"^# .+\n+", "", text, count=1)
    text = re.sub(r"^\[.+? · .+\n+", "", text, count=1)
    tokens = MARKDOWN.parse(text)
    headings = []
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            title = tokens[i+1].content.replace(chr(96), "")
            anchor = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            token.attrSet("id", anchor)
            if token.tag == "h2":
                headings.append((anchor, title))
        for child in token.children or ():
            if child.type == "link_open":
                child.attrSet("href", destination(guide.source, child.attrGet("href")))
        if token.type == "fence" and token.info == "mermaid":
            token.type = "html_block"
            token.content = diagram(slug)
    body = MARKDOWN.renderer.render(tokens, MARKDOWN.options, {})
    body = body.replace("<table>", '<div class="scroll" tabindex="0"><table>').replace("</table>", "</table></div>")
    if slug in ("offline", "install", "learning", "tuning", "models"):
        body = diagram(slug) + body
    if slug == "examples":
        if list(EXAMPLES) != [key for key, _ in headings]:
            raise ValueError("Each example requires a matching heading")
        sections = body.split("<h2 ")
        for i, filename in enumerate(EXAMPLES.values(), 1):
            sample = escape((Path("examples") / filename).read_text())
            sections[i] += f'<a href="{filename}" download>Download {filename} ↓</a><pre><code>{sample}</code></pre>'
        body = "<h2 ".join(sections)
    if slug == "learning":
        body = body.replace('<h2 id="verify-move-or-restore-one-point-in-time">',
                            diagram("recovery") + '<h2 id="verify-move-or-restore-one-point-in-time">')
    return body, headings


def groups():
    return groupby(PAGES.items(), lambda pair: pair[1].section)


def sidebar(current):
    links = []
    for section, group in groups():
        links.append(f"<b>{escape(section)}</b>")
        for slug, guide in group:
            active = ' aria-current="page"' if slug == current else ""
            links.append(f'<a href="../{slug}/"{active}>{guide.title}</a>')
    return '<nav class="library" aria-label="All guides">' + "".join(links) + "</nav>"


def pager(current):
    order = list(PAGES)
    index = order.index(current)
    adjacent = []
    for offset, label in ((-1, "← Previous"), (1, "Next →")):
        i = index + offset
        slug = order[i] if 0 <= i < len(order) else "guides"
        title = PAGES[slug].title if slug in PAGES else "All guides"
        adjacent.append(f'<a href="../{slug}/"><small>{label}</small>{title}</a>')
    return '<nav class="pager" aria-label="Adjacent guides">' + "".join(adjacent) + "</nav>"


def catalog():
    items = []
    for section, group in groups():
        items.append(f'<h2>{escape(section)}</h2><div class="cards">')
        for slug, guide in group:
            items.append(f'''<a href="../{slug}/"><h3>{guide.title} <span aria-hidden="true">→</span></h3>
<p>{escape(guide.summary)}</p></a>''')
        items.append("</div>")
    return "".join(items)


def layout(slug, title, description, body, headings):
    chrome = HOME[HOME.index('<a class="skip"'):HOME.index("</header>")+9]
    footer = HOME[HOME.index("<footer>"):]
    chrome = chrome.replace('href="#how"', 'href="../architecture/"').replace('href="#deploy"', 'href="../install/"')
    chrome = chrome.replace('href="#credits"', 'href="../#credits"').replace('href="guides/"', 'href="../guides/"')
    chrome = chrome.replace('href="./"', 'href="../"').replace('src="brand/', 'src="../brand/')
    footer = footer.replace('href="./"', 'href="../"').replace('src="brand/', 'src="../brand/')
    contents = "".join(f'<a href="#{key}">{escape(text)}</a>' for key, text in headings)
    search = '''<div class="search" role="search" hidden>
<input type="search" placeholder="Search guides and sections" aria-label="Search guides and sections" autocomplete="off">
<div class="results" hidden></div></div>'''
    if slug == "guides":
        content = f'''<main id="content" class="catalog wrap"><p class="label">Documentation</p>
<h1>{title}</h1><p class="summary">{description}</p>{search}{body}</main>'''
    else:
        content = f'''<div class="reader"><div class="side">{search}{sidebar(slug)}</div>
<main id="content" class="manual"><div class="crumb"><a href="../guides/">Guides</a> / {escape(PAGES[slug].section)}</div>
<h1>{title}</h1><p class="summary">{description}</p>
{body}{pager(slug)}</main>
<nav class="toc" aria-label="On this page"><b>On this page</b>{contents}<a href="#content">Back to top ↑</a></nav></div>'''
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · ShieldWarden</title><meta name="description" content="{description}">
<link rel="icon" href="../brand/shieldwarden.svg" type="image/svg+xml">
<link rel="stylesheet" href="../site.css"><link rel="stylesheet" href="../guides.css">
<script defer src="../guides.js"></script></head><body>{chrome}{content}{footer}'''


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Choose an empty output directory")
    shutil.copytree(DOCS / "brand", out / "brand")
    for asset in ("index.html", "site.js", "site.css", "guides.css", "guides.js"):
        shutil.copy(DOCS / asset, out)
    index = []
    for slug, page in PAGES.items():
        body, headings = render(slug, page)
        index.append([slug, page.title, page.summary, headings])
        (out / slug).mkdir()
        (out / slug / "index.html").write_text(layout(slug, page.title, escape(page.summary), body, headings))
    for filename in EXAMPLES.values():
        shutil.copy(Path("examples") / filename, out / "examples")
    (out / "search.json").write_text(json.dumps(index))
    (out / "guides").mkdir()
    (out / "guides/index.html").write_text(layout("guides", "ShieldWarden guides",
        "Start with the request path, install a test route or jump straight to the Helm settings.", catalog(), []))
    validate(out)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
