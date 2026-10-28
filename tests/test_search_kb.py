"""Help-centre search: known questions find the right article, and results are well formed.

No database and no network: the search only reads the markdown files in kb/.
"""

import pytest

from agent.kb import KB_DIR, NOTHING_FOUND, load_chunks, search_kb, split_into_chunks


def doc_ids(query, audience=None):
    return [result["doc_id"] for result in search_kb(query, audience)["results"]]


@pytest.mark.parametrize("query, doc_id", [
    ("barrier won't open", "kb-002"),
    ("how do I appeal a parking fine", "kb-028"),
    ("when do I get paid for my driveway", "kb-033"),
    ("is there an EV charger", "kb-025"),
    ("change my number plate", "kb-020"),
    ("my car park is full", "kb-004"),
    ("code for the gate doesn't work", "kb-003"),
    ("I feel unsafe", "kb-037"),
    ("monthly booking cancel", "kb-013"),
])
def test_known_questions_find_their_article_in_the_top_3(query, doc_id):
    assert doc_id in doc_ids(query)[:3]


@pytest.mark.xfail(strict=True, reason="keyword search can't match different words for the same thing")
@pytest.mark.parametrize("query, doc_id", [
    ("someone is parked in my space", "kb-001"),    # the article says "occupied", never "parked"
    ("I got a parking ticket", "kb-027"),           # the article says "parking fine" and "PCN", never "ticket"
])
def test_questions_keyword_search_misses_today(query, doc_id):
    # The baseline that embeddings will be measured against. strict=True: if one of these
    # starts passing, the test fails, as a reminder to move it up to the list above.
    assert doc_id in doc_ids(query)[:3]


def test_every_article_is_searchable_and_every_chunk_keeps_its_details():
    chunks = load_chunks()
    assert len({chunk["doc_id"] for chunk in chunks}) == len(list(KB_DIR.glob("*.md")))
    for chunk in chunks:
        assert all(chunk[name] for name in ("doc_id", "title", "category", "audience", "last_updated", "text"))


def test_results_carry_what_the_agent_needs_to_name_and_date_the_source():
    results = search_kb("change my number plate")["results"]
    assert results and all(set(result) == {"doc_id", "title", "last_updated", "text"} for result in results)


def test_returns_at_most_top_k_results():
    assert len(search_kb("refund")["results"]) == 4
    assert len(search_kb("refund", top_k=2)["results"]) == 2


def test_audience_filter_keeps_articles_written_for_both():
    audience_of = {chunk["doc_id"]: chunk["audience"] for chunk in load_chunks()}
    for_drivers, for_owners = doc_ids("when do I get paid", "driver"), doc_ids("when do I get paid", "space_owner")

    assert for_drivers and all(audience_of[doc_id] in ("driver", "both") for doc_id in for_drivers)
    assert for_owners and all(audience_of[doc_id] in ("space_owner", "both") for doc_id in for_owners)
    assert for_owners[0] == "kb-033" and "kb-033" not in for_drivers         # payouts are for owners
    assert any(audience_of[doc_id] == "both" for doc_id in for_owners)       # kb-023, receipts


def test_no_matching_words_means_no_results_and_says_so():
    assert search_kb("capital of France") == {"results": [], "message": NOTHING_FOUND}


def test_an_unknown_audience_is_an_error():
    assert "error" in search_kb("payouts", audience="manager")


def test_an_article_is_split_at_its_headings():
    body = "\n# Title\n\nIntro text.\n\n## First\n\nOne.\n\n## Second\n\nTwo.\n"
    assert split_into_chunks(body) == ["Intro text.", "## First\n\nOne.", "## Second\n\nTwo."]


def test_an_article_without_headings_is_cut_into_200_word_pieces():
    body = "\n# Title\n\n" + " ".join(f"word{n}" for n in range(450))
    assert [len(piece.split()) for piece in split_into_chunks(body)] == [200, 200, 50]
