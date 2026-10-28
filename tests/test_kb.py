"""Checks that the help-centre articles in kb/ are well formed.

The front matter is parsed by hand (it is only "key: value" lines) so we
don't need a YAML library.
"""

from datetime import date
from pathlib import Path

import pytest

from agent.config import NOW

KB_DIR = Path(__file__).resolve().parent.parent / "kb"

REQUIRED_FIELDS = ["doc_id", "title", "category", "audience", "last_updated"]
ALLOWED_CATEGORIES = {
    "bookings", "cancellations", "refunds", "access", "monthly", "vehicles",
    "payments", "ev_charging", "pcns", "events", "space_owners", "account",
    "safety",
}
ALLOWED_AUDIENCES = {"driver", "space_owner", "both"}


def parse_front_matter(path):
    """Return the front matter of an article as a dict of strings."""
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines and lines[0] == "---", f"{path.name}: must start with '---'"
    end = lines.index("---", 1)  # raises ValueError if never closed
    fields = {}
    for line in lines[1:end]:
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


ARTICLES = sorted(KB_DIR.glob("*.md"))


def test_article_count_is_between_30_and_40():
    assert 30 <= len(ARTICLES) <= 40, f"found {len(ARTICLES)} articles"


def test_doc_ids_are_unique():
    ids = [parse_front_matter(p)["doc_id"] for p in ARTICLES]
    duplicates = {i for i in ids if ids.count(i) > 1}
    assert not duplicates, f"duplicate doc_ids: {duplicates}"


@pytest.mark.parametrize("path", ARTICLES, ids=lambda p: p.name)
def test_front_matter_is_valid(path):
    fields = parse_front_matter(path)

    for name in REQUIRED_FIELDS:
        assert fields.get(name), f"missing or empty field: {name}"

    assert fields["category"] in ALLOWED_CATEGORIES, fields["category"]
    assert fields["audience"] in ALLOWED_AUDIENCES, fields["audience"]
    # fromisoformat raises ValueError for anything that isn't a real date
    date.fromisoformat(fields["last_updated"])


def test_no_article_is_dated_after_now():
    """Articles can't come from the future. The outdated-article trap (kb-015) and the
    "prefer the newest source" rule both rely on these dates. kb-013 was re-dated to
    2026-10-01 on purpose in spec 04b, which is still before NOW (2026-10-05)."""
    for path in ARTICLES:
        dated = date.fromisoformat(parse_front_matter(path)["last_updated"])
        assert dated <= NOW.date(), f"{path.name} is dated {dated}, after NOW"
