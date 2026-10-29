"""The help centre: the articles in kb/, split into chunks, and a keyword search over them.

The search uses BM25, the classic keyword-ranking formula: a chunk scores higher when it
contains more of the question's words, and rare words (like "ANPR") count for more than
common ones (like "booking"). It's the baseline that embeddings search will have to beat.
"""

import re
from functools import cache

from rank_bm25 import BM25Okapi

from agent import config, tracing

KB_DIR = config.ROOT / "kb"
CHUNK_FIELDS = ("doc_id", "title", "category", "audience", "last_updated")
RESULT_FIELDS = ("doc_id", "title", "last_updated", "text")
AUDIENCES = ("driver", "space_owner")          # articles marked "both" match either
WORDS_PER_CHUNK = 200                           # only for an article with no ## headings
DEFAULT_TOP_K = 4
NOTHING_FOUND = "No help-centre articles matched that search."

# Words too common to say anything about a question, plus the pieces of "won't", "it's" and
# so on. Without this list, "capital of France" matched articles on the word "of".
STOP_WORDS = set("""
    a about am an and are as at be been but by can could did do does for from get got has have
    how i if in into is it its me my no not of on or our so that the their them then there they
    this to up us was we were what when where which who why will with would you your
    s t d ll m re ve don won isn doesn didn couldn wasn aren
""".split())


def read_article(path):
    """Return (the front matter as a dict of strings, the markdown body after it)."""
    _, front_matter, body = path.read_text(encoding="utf-8").split("---\n", 2)
    fields = {}
    for line in front_matter.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, body


def split_into_chunks(body):
    """Split an article at its ## headings, keeping each heading with its text. The
    introduction before the first heading is a chunk of its own. An article with no
    headings is cut into pieces of about 200 words instead."""
    body = re.sub(r"^# .*$", "", body, count=1, flags=re.M)    # the title is kept separately
    if not re.search(r"^## ", body, flags=re.M):
        words = body.split()
        return [" ".join(words[i:i + WORDS_PER_CHUNK]) for i in range(0, len(words), WORDS_PER_CHUNK)]
    sections = re.split(r"^(?=## )", body, flags=re.M)
    return [section.strip() for section in sections if section.strip()]


def load_chunks():
    """Every chunk of every article, each carrying its article's front matter."""
    chunks = []
    for path in sorted(KB_DIR.glob("*.md")):
        fields, body = read_article(path)
        for text in split_into_chunks(body):
            chunks.append({**{name: fields[name] for name in CHUNK_FIELDS}, "text": text})
    return chunks


def words_in(text):
    """The words that matter, in lower case: "Barrier won't open!" -> ["barrier", "open"]."""
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOP_WORDS]


@cache
def search_index():
    """Load the chunks and build their BM25 index once, the first time anyone searches."""
    chunks = load_chunks()
    # The title goes into every chunk's words, so each section still matches its article's topic.
    index = BM25Okapi([words_in(f"{chunk['title']} {chunk['text']}") for chunk in chunks])
    return chunks, index


def is_for(chunk, audience):
    """No audience means everyone; an article marked "both" is for drivers and space owners."""
    return audience is None or chunk["audience"] in (audience, "both")


def search_kb(query, audience=None, top_k=DEFAULT_TOP_K):
    """Return the help-centre chunks that best match the query, best first."""
    if audience is not None and audience not in AUDIENCES:
        return {"error": "audience must be driver or space_owner, or left out."}
    with tracing.search(query, audience) as span:
        chunks, index = search_index()
        ranked = sorted(zip(index.get_scores(words_in(query)), chunks), key=lambda pair: pair[0], reverse=True)
        # A score of 0 means the chunk shares no words with the query, so it isn't a match at all.
        matches = [(score, chunk) for score, chunk in ranked if score > 0 and is_for(chunk, audience)][:top_k]
        span.record(for_the_trace(matches))
    if not matches:
        return {"results": [], "message": NOTHING_FOUND}
    return {"results": [{name: chunk[name] for name in RESULT_FIELDS} for _, chunk in matches]}


def for_the_trace(matches):
    """The ranked results as a trace shows them: rank, article, date, score and a snippet."""
    return [{"rank": rank, "doc_id": chunk["doc_id"], "title": chunk["title"],
             "last_updated": chunk["last_updated"], "score": round(float(score), 3), "text": chunk["text"][:200]}
            for rank, (score, chunk) in enumerate(matches, start=1)]


SEARCH_KB_TOOL = {
    "name": "search_kb",
    "description": (
        "Search the help centre: the articles that explain how parking with JustPark works. "
        "Use this first for any question about how something works, rather than the details of one "
        "booking: getting in (barriers, number plate cameras, gate codes), occupied spaces and full car "
        "parks, cancelling and refunds, monthly bookings and billing, vehicles and number plates, "
        "payments, fees and receipts, EV charging, parking fines, events and airports, accounts, "
        "feeling unsafe, and space owners' questions about listing, prices and payouts. "
        "Needs a short query in plain words, such as \"barrier won't open\" or \"cancel monthly booking\". "
        "It matches words exactly, so if nothing useful comes back, try once more with the words an "
        "article would use, such as \"space occupied\" rather than \"someone's parked in my space\". "
        "Set audience to driver or space_owner to search only the articles written for them; leave it "
        "out if you're not sure. "
        "Returns up to 4 matching sections, best first, each with the article's doc_id, title, "
        "last_updated date and the section's text, or no results and a message if nothing matched. "
        "Answer only from these results, and name the title of the article you used."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What to search for, in a few plain words."},
            "audience": {
                "type": "string",
                "enum": list(AUDIENCES),
                "description": "Optional. driver or space_owner, to search only the articles written for them.",
            },
        },
        "required": ["query"],
        "additionalProperties": False,
    },
    "strict": True,
}
