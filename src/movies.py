"""Where the agent collects facts about a movie: Wikipedia's public API (no key needed)."""
import json
import re
import urllib.parse
import urllib.request

API = "https://en.wikipedia.org/w/api.php"
AGENT = "BingeBite/1.0 (student hackathon project; movie snack planner)"
STORY = re.compile(r"^(plot|synopsis|story|premise|summary|storyline)\b", re.I)


def ask(**params):
    url = API + "?" + urllib.parse.urlencode({"format": "json", "formatversion": 2, **params})
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=8) as r:
        return json.load(r)


def search(query):
    hits = ask(action="query", list="search", srsearch=query[:120], srlimit=6)["query"]["search"]
    return [{"page": h["title"], "about": re.sub(r"<[^>]+>", "", h["snippet"])} for h in hits]


def story_of(text):
    """The plot section if there is one, otherwise the start of the page."""
    parts = re.split(r"^==\s*([^=].*?)\s*==\s*$", text, flags=re.M)
    for head, body in zip(parts[1::2], parts[2::2]):
        if STORY.match(head) and len(body.strip()) > 200:
            return body.strip()
    return text.strip()


def runtime_of(wikitext):
    m = re.search(r"\|\s*(?:runtime|running_time)\s*=([^\n]*(?:\n\*[^\n]*)*)", wikitext, re.I)
    m = m and re.search(r"(\d{2,3})\s*(?:&nbsp;|\s)*min", m[1]) or m and re.search(r"duration\|m=(\d{2,3})", m[1])
    return int(m[1]) if m else None


def read(page):
    p = ask(action="query", prop="extracts|revisions|info", inprop="url", explaintext=1, redirects=1,
            rvprop="content", rvslots="main", titles=page)["query"]["pages"][0]
    if p.get("missing") or not p.get("extract"):
        return None
    wikitext = p["revisions"][0]["slots"]["main"]["content"] if p.get("revisions") else ""
    return {"page": p["title"], "url": p.get("fullurl"), "runtime_minutes": runtime_of(wikitext),
            "intro": p["extract"][:700], "story": story_of(p["extract"])[:9000]}
