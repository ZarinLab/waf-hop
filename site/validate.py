"""Check every generated path and fragment, including deployments under a project prefix."""
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name == "id":
                if value in self.ids:
                    raise ValueError(f"Duplicate id: {value}")
                self.ids.add(value)
            if name in ("href", "src"):
                self.urls.append(value)


def validate(out):
    pages = {}
    base = "https://zarinlab.github.io/shieldwarden/"
    for file in out.rglob("*.html"):
        parsed = Links()
        parsed.feed(file.read_text())
        pages[file.relative_to(out).as_posix()] = parsed
    count = 0
    for path, page in pages.items():
        for href in page.urls:
            url = urlsplit(urljoin(base + path, href))
            if url.hostname != "zarinlab.github.io":
                if url.hostname == "github.com" and url.path.endswith(".md"):
                    raise ValueError(f"Use an on-site guide: {href}")
                continue
            key = url.path.removeprefix("/shieldwarden/")
            if not url.path.startswith("/shieldwarden/") or not (out / key).exists():
                raise ValueError(f"Missing target in {path}: {href}")
            if (out / key).is_dir():
                key += "index.html"
            if url.fragment and url.fragment not in pages[key].ids:
                raise ValueError(f"Missing anchor in {path}: {href}")
            count += 1
    print(f"Validated {len(pages)} pages and {count} internal links and assets")
