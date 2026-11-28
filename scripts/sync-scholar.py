"""Save the public Google Scholar profile's publication list as JSON."""

import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
SCHOLAR = "https://scholar.google.com"


class ScholarProfile(HTMLParser):
    def __init__(self):
        super().__init__()
        self.name = ""
        self.has_more = None
        self.rows = []
        self.row = None
        self.capture = None
        self.fragments = []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        classes = attributes.get("class", "").split()
        element_id = attributes.get("id")
        if tag == "div" and element_id == "gsc_prf_in":
            self.capture = (tag, "name")
        elif tag == "button" and element_id == "gsc_bpf_more":
            self.has_more = "disabled" not in attributes
        elif tag == "tr" and "gsc_a_tr" in classes:
            self.row = {"metadata": []}
        elif self.row is not None and self.capture is None:
            if tag == "a" and "gsc_a_at" in classes:
                self.row["link"] = attributes.get("href", "")
                self.capture = (tag, "title")
            elif tag == "div" and "gs_gray" in classes:
                self.capture = (tag, "metadata")
            elif tag == "td" and "gsc_a_y" in classes:
                self.capture = (tag, "year")

    def handle_data(self, data):
        if self.capture:
            self.fragments.append(data)

    def handle_endtag(self, tag):
        if self.capture and tag == self.capture[0]:
            field = self.capture[1]
            value = " ".join("".join(self.fragments).split())
            if field == "name":
                self.name = value
            elif field == "metadata":
                self.row[field].append(value)
            else:
                self.row[field] = value
            self.capture = None
            self.fragments = []
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def publications(html, name, profile_id):
    profile = ScholarProfile()
    profile.feed(html)
    profile.close()
    if profile.name != name or not profile.rows or profile.has_more is not False:
        raise ValueError("Expected a complete, nonempty Google Scholar profile")

    papers = []
    seen = set()
    for row in profile.rows:
        citation_id = parse_qs(urlsplit(row.get("link", "")).query).get(
            "citation_for_view", [""]
        )[0]
        if (
            not re.fullmatch(re.escape(profile_id) + r":[\w-]+", citation_id)
            or citation_id in seen
            or not row.get("title")
            or len(row["metadata"]) != 2
            or "year" not in row
        ):
            raise ValueError("Unexpected Google Scholar publication markup")
        seen.add(citation_id)
        authors, venue = row["metadata"]
        year = row["year"]
        if year:
            venue = re.sub(r",\s*" + re.escape(year) + r"$", "", venue)
        query = urlencode({
            "view_op": "view_citation", "hl": "en", "user": profile_id,
            "citation_for_view": citation_id,
        })
        papers.append({
            "title": row["title"], "authors": authors, "venue": venue,
            "year": year, "url": f"{SCHOLAR}/citations?{query}",
        })
    return sorted(papers, key=lambda paper: paper["year"], reverse=True)


def fetch_publications(name, profile_id):
    query = urlencode({"user": profile_id, "hl": "en", "pagesize": 100})
    for host in (SCHOLAR, "https://scholar.google.co.uk", "https://scholar.google.ca"):
        request = Request(f"{host}/citations?{query}", headers={"Accept": "text/html"})
        try:
            with urlopen(request, timeout=20) as response:
                html = response.read().decode(response.headers.get_content_charset() or "utf-8")
            return publications(html, name, profile_id)
        except (URLError, TimeoutError, ValueError) as error:
            print(f"{host}: {error}", flush=True)
    raise SystemExit("Could not refresh the public Google Scholar profile")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, help="Use an already downloaded profile")
    args = parser.parse_args()
    config = json.loads((ROOT / "content.json").read_text(encoding="utf-8"))
    profile_id = parse_qs(urlsplit(config["scholar"]).query)["user"][0]
    if not re.fullmatch(r"[\w-]+", profile_id):
        raise ValueError("Invalid Google Scholar profile ID")
    if args.html:
        html = args.html.read_text(encoding="utf-8")
        papers = publications(html, config["name"], profile_id)
    else:
        papers = fetch_publications(config["name"], profile_id)
    (ROOT / "scholar-publications.json").write_text(
        json.dumps(papers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Loaded {len(papers)} papers from Google Scholar")


if __name__ == "__main__":
    main()
