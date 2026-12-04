import math

import pytest

from evra.notes.bm25 import Bm25, tokenize


def test_the_document_with_the_query_words_scores_highest() -> None:
    docs = [tokenize("we talked about lunch"), tokenize("the vendor quote is due Friday")]
    scores = Bm25(docs).scores(tokenize("vendor quote"))
    assert scores[1] > scores[0] == 0


def test_empty_query_or_corpus_gives_zeros() -> None:
    assert Bm25([["a"], ["b"]]).scores([]) == [0.0, 0.0]
    assert Bm25([]).scores(["a"]) == []


def test_idf_and_a_term_no_document_holds() -> None:
    """A term no document holds gets the highest IDF the corpus allows (df 0)."""
    bm = Bm25([["vendo", "quote"], ["vendo"], ["lunch"]])
    assert bm.idf("vendo") == pytest.approx(math.log(1 + (3 - 2 + 0.5) / (2 + 0.5)))
    assert bm.idf("never") == pytest.approx(math.log(1 + (3 + 0.5) / 0.5))
    assert bm.idf("never") > bm.idf("lunch") > bm.idf("vendo")
    # an average-length document holding a term once scores its IDF
    assert Bm25([["a", "b"], ["c", "d"]]).scores(["a"])[0] == pytest.approx(
        Bm25([["a", "b"], ["c", "d"]]).idf("a")
    )


def test_tokenize_lowercases_stems_and_drops_noise() -> None:
    assert tokenize("Promised the QUOTE, twice! 42 a") == ["promi", "quote", "twice"]
