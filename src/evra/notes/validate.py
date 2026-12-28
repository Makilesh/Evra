"""Mechanical grounding (BUILD.md §7.5). A kept bullet cites utterances that exist and is
supported by them: it shares at least 20% of its content words with them (5-letter prefixes, so
"agreed" matches "agree") or, when the words fall short and a meaning check is given, its
embedding is close enough to theirs (`SemanticCheck`, one batch for all such bullets). Every
number and name in it must still appear in what it cites ("twelve thousand" counts for 12,000,
and so does "12k"). Conversation carries context across turns, so a name or number said up to
three lines from a cited line gets that line added as a citation (the prep brief's check turns
that off: its sources are meetings, not lines). A typed note cited by its label (n:3, or user.3
as gemma4 writes it) cites the owner's notes, as [user] does; a brief's m:2 cites a meeting's
note. A cited source may have a title (a document passage's): it backs a name, and a number that
is part of the title's own words ("version two", "ISO 27001", "Q3 roadmap"), and nothing else."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

import structlog

from evra.llm.provider import LlmError
from evra.llm.schemas import NoteBullet, NoteDraft
from evra.notes.months import is_date_word, months_written_out
from evra.notes.semantic import SemanticCheck
from evra.notes.templates import Template

log = structlog.get_logger(__name__)

KEPT_BY_MEANING = "meaning"  # check_all's mark on a bullet the meaning check kept
MIN_OVERLAP = 0.2
NEARBY = 3  # a name or number said up to 3 lines away is cited from there
_THOUSANDS = re.compile(r"(\d+(?:\.\d+)?)\s?[kK]\b")
_RSQUO = chr(0x2019)  # typographic apostrophe
CITATION_RE = re.compile(r"^(u:[\w-]+|user|n:[\w-]+|m:\d+|d:\d+|w:\d+|g)$")
# One of the owner's notes by its label: A0 shows them as [n:3], and gemma4 also writes user.3.
# Either cites the notes, as "user" does.
_NOTE_LABEL = r"(?:n|user)[.:]\d+"
_NOTE_CITATION = re.compile(rf"^{_NOTE_LABEL}$")
_CITED = rf"(?:u:[\w-]+|m:\d+|d:\d+|{_NOTE_LABEL}|user)"
_CITED_LIST = rf"{_CITED}(?:\s*,\s*{_CITED})*"
_ROUND = r"(?:m|d):\d+"  # a meeting's note or a document's passage (A25's d:k)
# "[u:3]", "(m:2)" or "(d:1)" in the text moves out; round brackets hold m: and d: only, so
# "(user)" stays text
_INLINE = re.compile(rf"\s*(?:\[({_CITED_LIST})\]|\(({_ROUND}(?:\s*,\s*{_ROUND})*)\))")
_WORD = re.compile(rf"[A-Za-z0-9]+(?:['{_RSQUO}][A-Za-z]+)?")
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
# a word of a title, or of a point that may repeat it, with any number in it whole ("v2.1")
_TITLE_WORD = re.compile(rf"[A-Za-z0-9]+(?:(?<=\d)[.,:]\d[A-Za-z0-9]*)*(?:['{_RSQUO}][A-Za-z]+)?")
# an amount in a title ("45k"), which names nothing; the 2K of "Y2K" is no amount
_AMOUNT = re.compile(r"(?<![A-Za-z0-9])\d[\d.,]*\s?[kK]\b")
_IN_A_ROW = re.compile(r"[\s_-]*")  # all that may stand between two words of a repeated title
_CAPITALISED = re.compile(r"\b[A-Z][A-Za-z]+\b")
_HARD_STOPS = ".!?"  # only these start a new sentence; after : ; ( - a capital is a name
_LEADING_LABEL = re.compile(r"^(?:[A-Za-z']+ ?){1,3}:\s+")  # "Owner: ", "Them: "
# How an unknown capitalised word at a sentence start reads as a name: alone ("Owner: Marcus.")
# or followed by what people do ("Marcus will ...", "Marcus's deck").
_NAME_FOLLOWERS = re.compile(
    r"^(?:'s\b|\s*(?:[.,;)]|$)|\s+(?:will|and|has|is|was|said|agreed|asked|from)\b)"
)
_AMBIGUOUS = {"one", "first", "second"}  # alone they are rarely numbers ("the one thing")
_NOT_NAMES = {"you", "them", "i"}


def _wordlist(text: str) -> list[str]:
    return text.split()


STOPWORDS = frozenset(
    _wordlist(
        """a an the and or but if then so of to in on at by for with from as is are was were be
        been being am do does did done have has had having i me my we our us you your yours they
        them their he him his she her it its this that these those there here what which who whom
        whose when where why how all any both each few more most other some such no not nor only
        own same than too very can could will would shall should may might must just also about
        into over after before again further once up down out off under between during through
        above below because while until yes yeah okay ok right well like really think know get
        got going go let lets let's said says say mentioned discussed noted asked talked
        suggested explained shared raised agreed wants want plans need needs"""
    )
)

_SMALL = _wordlist(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen"
    " fifteen sixteen seventeen eighteen nineteen"
)
_SMALL_ORDINAL = _wordlist(
    "zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth"
    " thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth"
)

_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_VALUES = {
    **{w: i for i, w in enumerate(_SMALL)},
    **{w: i for i, w in enumerate(_SMALL_ORDINAL)},
    **{w: 20 + 10 * i for i, w in enumerate(_TENS)},
    "twentieth": 20,
    "thirtieth": 30,
}
_SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000}


@dataclass(frozen=True)
class CheckedBullet:
    text: str
    citations: tuple[str, ...]  # utterance ids, and "user"


@dataclass(frozen=True)
class CheckedSection:
    section_id: str
    title: str
    bullets: tuple[CheckedBullet, ...]


@dataclass(frozen=True)
class CheckedNote:
    summary: tuple[CheckedBullet, ...]
    sections: tuple[CheckedSection, ...]
    kept: int
    dropped: int
    drop_reasons: Mapping[str, int]
    rescued: int = 0  # of the kept, how many the meaning check kept


@dataclass(frozen=True)
class _Claim:
    text: str  # without inline citation marks
    cited: tuple[str, ...]  # utterance ids, and "user"
    source: str  # what the cited lines (and the user's notes) say


def _base(word: str) -> str:
    word = word.lower().replace(_RSQUO, "'")
    return word[:-2] if word.endswith("'s") else word


def _key(word: str) -> str:
    return _base(word)[:5]


def _content(words: Sequence[str]) -> set[str]:
    return {_key(w) for w in words if not w.isdigit() and len(w) > 1 and _base(w) not in STOPWORDS}


def _norm_number(text: str) -> str:
    return text.replace(",", "")


def _spoken_numbers(words: Sequence[str], *, lone_ambiguous: bool = True) -> set[str]:
    found: set[str] = set()
    total = current = 0
    run: list[str] = []
    for word in [*words, ""]:  # the empty sentinel flushes the last run
        if word in _VALUES:
            current += _VALUES[word]
            run.append(word)
        elif word in _SCALES and run:
            if word == "hundred":
                current *= 100
            else:
                total += current * _SCALES[word]
                current = 0
            run.append(word)
        elif word == "and" and run:
            continue
        else:
            if run and (lone_ambiguous or len(run) > 1 or run[0] not in _AMBIGUOUS):
                found.add(str(total + current))
            total = current = 0
            run = []
    return found


@dataclass(frozen=True)
class _Vocabulary:
    lower: frozenset[str]  # word forms the meeting uses in lowercase: ordinary words
    said: frozenset[str]  # every word form said in the meeting
    # who was on the call, by name (C6): known like "You" and "Them", never cited. Each name in
    # every form a bullet's names are read in: its words ("d'souza") and the capitalised pieces
    # _names finds ("souza")
    people: frozenset[str] = frozenset()


def name_forms(name: str) -> frozenset[str]:
    """Every form a name is read in: its words ("d'souza") and the capitalised pieces `_names`
    finds ("souza"). The name check knows these for who was on the call, and a task's owner is
    matched on them (`extract.normalise_owner`)."""
    words = {_base(word) for word in _WORD.findall(name)}
    return frozenset(words | {piece.lower() for piece in _CAPITALISED.findall(name)})


def _vocabulary(texts: Iterable[str], people: Iterable[str] = ()) -> _Vocabulary:
    lower: set[str] = set()
    said: set[str] = set()
    for text in texts:
        for word in _WORD.findall(text):
            said.add(_base(word))
            if word[0].islower():
                lower.add(_base(word))
    known = frozenset(form for name in people for form in name_forms(name))
    return _Vocabulary(frozenset(lower), frozenset(said), known)


def _names(text: str, vocabulary: _Vocabulary) -> set[str]:
    """Capitalised words that must come from the transcript. At a sentence start a capital
    means nothing, so there a word counts only if the meeting never uses it in lowercase
    (a name it said, like "Priya") or it is unknown and reads like a name ("Marcus will").
    A month's short form beside a day or a year is read as the month."""
    text = months_written_out(text)
    label = _LEADING_LABEL.match(text)
    found: set[str] = set()
    for match in _CAPITALISED.finditer(text):
        word = match.group(0).lower()
        if word in STOPWORDS or word in _NOT_NAMES:
            continue
        before = text[: match.start()].rstrip()
        at_start = not before or before[-1] in _HARD_STOPS
        at_start = at_start or (label is not None and match.start() == label.end())
        if at_start and (
            word in vocabulary.lower
            or (word not in vocabulary.said and not _NAME_FOLLOWERS.match(text[match.end() :]))
        ):
            continue
        found.add(word)
    return found


def _citations(bullet: NoteBullet) -> tuple[str, list[str]]:
    raw = list(bullet.citations)
    for match in _INLINE.finditer(bullet.text):
        raw.extend(part.strip() for part in (match.group(1) or match.group(2)).split(","))
    text = " ".join(_INLINE.sub("", bullet.text).split())
    return text, [c.strip().strip("[]").strip() for c in raw]


def _claim(
    bullet: NoteBullet,
    aliases: Mapping[str, str],
    utterance_text: Mapping[str, str],
    user_notes: str,
) -> tuple[_Claim | None, str]:
    """Stage 1, the citations: the claim and what it validly cites, or why there is none."""
    text, raw = _citations(bullet)
    cited: list[str] = []
    for citation in raw:
        if _NOTE_CITATION.match(citation):
            citation = "user"
        if not CITATION_RE.match(citation):
            continue
        if citation == "user":
            target = "user" if user_notes else None
        else:
            target = aliases.get(citation)
            if target is not None and target not in utterance_text:
                target = None
        if target is not None and target not in cited:
            cited.append(target)
    if not text:
        return None, "empty"
    if not cited:
        return None, "no_valid_citation"
    source = " ".join(user_notes if c == "user" else utterance_text[c] for c in cited)
    return _Claim(text, tuple(cited), source), ""


def content_words(text: str) -> int:
    """How many content words the text has, as the word check counts them."""
    return len(_content(_WORD.findall(text)))


def shared_words(text: str, source: str) -> int:
    """How many of the text's content words the source says: the word check's measure."""
    said = {_key(w) for w in _WORD.findall(source)}
    return len(_content(_WORD.findall(text)) & said)


def _shares_words(claim: _Claim) -> bool:
    """Stage 2, the words: at least MIN_OVERLAP of the claim's content words are cited."""
    words = content_words(claim.text)
    return words > 0 and shared_words(claim.text, claim.source) / words >= MIN_OVERLAP


def _details(
    claim: _Claim,
    aliases: Mapping[str, str],
    utterance_text: Mapping[str, str],
    vocabulary: _Vocabulary,
    nearby: int,
    near_prefix: str | None = None,
    titles: Mapping[str, str] | None = None,
    kinds: Mapping[str, str] | None = None,
) -> tuple[CheckedBullet | None, str]:
    """Stage 3, numbers and names: each must be in what the claim cites, or said up to `nearby`
    lines from it (that line is then cited too). The `titles` of what it cites back a name that
    is no month or weekday, and
    a number that is part of a title it repeats (`_without_named_numbers`); their `kinds` back a
    name alone."""
    text, cited = claim.text, list(claim.cited)
    have_numbers, have_names = _facts(claim.source)
    own_titles = [titles[c] for c in cited if c in titles] if titles else []
    own_kinds = [kinds[c] for c in cited if c in kinds] if kinds else []
    for title in (*own_titles, *own_kinds):  # a date is something a document says, not its name
        have_names |= {word for word in _facts(title)[1] if not is_date_word(word)}
    claimed = _without_named_numbers(text, own_titles) if own_titles else text
    missing_numbers = _claim_numbers(claimed) - have_numbers
    missing_names = _names(text, vocabulary) - have_names - vocabulary.people
    contexts = _number_contexts(claimed)
    for extra in _nearby(cited, aliases, utterance_text, nearby, near_prefix):
        if not missing_numbers and not missing_names:
            break
        line = utterance_text[extra]
        numbers, names = _facts(line, lone_ambiguous=False)
        keys = {_key(w) for w in _WORD.findall(line)}
        # a number counts only from a line about the same thing ("October 14", not "180 ms")
        found_numbers = {n for n in missing_numbers & numbers if contexts.get(n, set()) & keys}
        found_names = missing_names & names
        if found_numbers or found_names:
            cited.append(extra)  # the detail was said there: cite it too
            missing_numbers -= found_numbers
            missing_names -= found_names
    if missing_numbers:
        return None, "number_not_cited"
    if missing_names:
        return None, "name_not_cited"
    return CheckedBullet(text, tuple(cited)), ""


def _expand_thousands(text: str) -> str:
    def expand(match: re.Match[str]) -> str:
        value = float(match.group(1)) * 1000
        return str(int(value)) if value.is_integer() else str(value)

    return _THOUSANDS.sub(expand, text)


def _word_pairs(text: str) -> dict[int, tuple[str, str]]:
    """Each two words in a row, by the first one's position. Punctuation between them ends the
    row; a space, a hyphen or an underscore (a file name's space) does not."""
    return {
        i: (_base(a.group(0)), _base(b.group(0)))
        for i, (a, b) in enumerate(pairwise(_TITLE_WORD.finditer(text)))
        if _IN_A_ROW.fullmatch(text, a.end(), b.start())
    }


def _has_digit(word: str) -> bool:
    return any(c.isdigit() for c in word)


def _numbered_name(word: str) -> bool:
    """A word that begins with a letter and holds digits ("Q3", "v2"); "30min" is an amount."""
    return word[0].isalpha() and _has_digit(word)


def _names_a_thing(word: str) -> bool:
    """A content word that is no number, month or weekday: what a number in a title numbers."""
    number = _has_digit(word) or word in _VALUES or word in _SCALES
    return _is_content(word) and not number and not is_date_word(word)


def _number_words(words: Sequence[str]) -> list[range]:
    """Where each number stands in `words`: "27001", "q3", "two hundred and forty", "2 hundred"."""
    found: list[range] = []
    for i, word in enumerate(words):
        spelled = word in _VALUES or word in _SCALES
        if spelled and found:
            last = found[-1][-1]
            if _has_digit(words[last]):
                goes_on = i == last + 1 and word in _SCALES
            else:
                goes_on = all(w == "and" for w in words[last + 1 : i])
            if goes_on:
                found[-1] = range(found[-1][0], i + 1)
                continue
        if spelled or _NUMBER.fullmatch(word) or _numbered_name(word):
            found.append(range(i, i + 1))
    return found


def _without_named_numbers(text: str, titles: Sequence[str]) -> str:
    """The text with each number that only names one of the `titles` crossed out. It is inside two
    or more of the title's words that the text repeats in a row, right after a word that names a
    thing ("version two", "ISO 27001"), or, when it is in a word of its own like "Q3" or "v2", with
    such a word on either side ("Q3 roadmap", "API v2"). Everything else is something the text
    says: a count ("in two weeks"), a date ("March 2026", "2 May"), a quarter ("in Q3"), an amount
    ("45k"), and a number that goes on outside the title's words ("version two hundred")."""
    text = _expand_thousands(text)  # "45k" is an amount here, as it is where numbers are read
    titles = [_expand_thousands(_AMOUNT.sub(" · ", title)) for title in titles]
    title_pairs = {pair for title in titles for pair in _word_pairs(title).values()}
    pairs = _word_pairs(text)
    repeated = {i for i, pair in pairs.items() if pair in title_pairs}  # words i and i + 1
    found = list(_TITLE_WORD.finditer(text))
    words = [_base(match.group(0)) for match in found]
    for number in _number_words(words):
        first, last = number[0], number[-1]
        after = first - 1 in repeated and _names_a_thing(words[first - 1])
        before = first in repeated and _names_a_thing(words[first + 1])
        named = after or (_numbered_name(words[first]) and before)
        a_date = last in pairs and is_date_word(pairs[last][1])
        if named and not a_date and repeated.issuperset(range(first, last)):
            start, end = found[first].start(), found[last].end()
            # with a word as long, so what stands around it is never read as one number
            text = f"{text[:start]}{'x' * (end - start)}{text[end:]}"
    return text


def _claim_numbers(text: str) -> set[str]:
    """The numbers a claim must find in what it cites."""
    numbers = {_norm_number(n) for n in _NUMBER.findall(_expand_thousands(text))}
    words = [w.lower() for w in _WORD.findall(text)]
    return numbers | _spoken_numbers(words, lone_ambiguous=False)


def _is_content(word: str) -> bool:
    return not word.isdigit() and len(word) > 1 and _base(word) not in STOPWORDS


def _number_contexts(text: str) -> dict[str, set[str]]:
    """For each written number in a claim, the content words right before and after it."""
    expanded = _expand_thousands(text)
    contexts: dict[str, set[str]] = {}
    for match in _NUMBER.finditer(expanded):
        before = [w for w in _WORD.findall(expanded[: match.start()]) if _is_content(w)]
        after = [w for w in _WORD.findall(expanded[match.end() :]) if _is_content(w)]
        keys = {_key(w) for w in before[-1:] + after[:1]}
        contexts.setdefault(_norm_number(match.group(0)), set()).update(keys)
    return contexts


def _facts(source: str, *, lone_ambiguous: bool = True) -> tuple[set[str], set[str]]:
    """Numbers (written or spoken) and word forms in a piece of transcript; in the forms, which
    the name check reads, a month's short form beside a day or a year is the month too."""
    words = _WORD.findall(source)
    numbers = {_norm_number(n) for n in _NUMBER.findall(source)}
    numbers |= _spoken_numbers([w.lower() for w in words], lone_ambiguous=lone_ambiguous)
    written_out = _WORD.findall(months_written_out(source))
    return numbers, {_base(w) for w in [*words, *written_out]}


def _nearby(
    cited: Sequence[str],
    aliases: Mapping[str, str],
    utterance_text: Mapping[str, str],
    nearby: int,
    near_prefix: str | None = None,
) -> list[str]:
    """Utterances within `nearby` lines of the cited ones, closest first. A position is the
    number in an alias, so with `near_prefix` only aliases starting with it have one: a
    document passage d:3 is then never beside line u:2 or u:4."""
    position = {
        uid: int(alias[2:])
        for alias, uid in aliases.items()
        if alias[2:].isdigit() and (near_prefix is None or alias.startswith(near_prefix))
    }
    by_position = {n: uid for uid, n in position.items()}
    anchors = [position[c] for c in cited if c in position]
    found: list[str] = []
    for distance in range(1, nearby + 1):
        for anchor in anchors:
            for n in (anchor - distance, anchor + distance):
                uid = by_position.get(n)
                if uid is not None and uid in utterance_text and uid not in (*cited, *found):
                    found.append(uid)
    return found


class Grounder:
    """Checks bullets against one meeting; the vocabulary is built once. With a meaning check,
    `check_all` also keeps a bullet whose words fall short of what it cites but whose meaning
    is close enough to it. `people` are the names of who was on the call, which every prompt
    gives (C6): a bullet may say them without a line that does. `nearby` is how many lines
    away a cited line's names and numbers are still found; 0 for sources that are not lines.
    `near_prefix` ("u:") limits those neighbours to the aliases starting with it, when lines are
    checked beside sources that are not lines (document passages, d:k). `titles`, by alias, are
    what cited sources are called, and `kinds` what kind of file each is ("pdf"): a bullet citing
    one may name it (`_details`). Neither says anything itself, so the words, the meaning and the
    vocabulary never read them."""

    def __init__(
        self,
        *,
        aliases: Mapping[str, str],
        utterance_text: Mapping[str, str],
        user_notes: str = "",
        semantic: SemanticCheck | None = None,
        people: Iterable[str] = (),
        nearby: int = NEARBY,
        near_prefix: str | None = None,
        titles: Mapping[str, str] | None = None,
        kinds: Mapping[str, str] | None = None,
    ) -> None:
        self._aliases = aliases
        self._utterance_text = utterance_text
        self._user_notes = user_notes
        self._semantic = semantic
        self._nearby = nearby
        self._near_prefix = near_prefix
        self._titles = {aliases[a]: title for a, title in (titles or {}).items() if a in aliases}
        self._kinds = {aliases[a]: kind for a, kind in (kinds or {}).items() if a in aliases}
        self._vocabulary = _vocabulary([*utterance_text.values(), user_notes], people)

    @property
    def semantic(self) -> SemanticCheck | None:
        """The meaning check, for a caller that checks a whole note with the same one."""
        return self._semantic

    def check(self, bullet: NoteBullet) -> tuple[CheckedBullet | None, str]:
        """One bullet, by its words alone (no meaning check)."""
        claim, reason = _claim(bullet, self._aliases, self._utterance_text, self._user_notes)
        if claim is None:
            return None, reason
        if not _shares_words(claim):
            return None, "unsupported"
        return self._details(claim)

    def check_all(self, bullets: Sequence[NoteBullet]) -> list[tuple[CheckedBullet | None, str]]:
        """Each bullet's verdict, in order: `(bullet, "")` kept by its words, `(bullet,
        KEPT_BY_MEANING)` kept by the meaning check, `(None, reason)` dropped. The bullets the
        word check calls unsupported are scored in one batch; those close enough in meaning
        then still need their numbers and names."""
        verdicts: list[tuple[CheckedBullet | None, str]] = []
        candidates: list[tuple[int, _Claim]] = []
        for bullet in bullets:
            claim, reason = _claim(bullet, self._aliases, self._utterance_text, self._user_notes)
            if claim is None:
                verdicts.append((None, reason))
            elif _shares_words(claim):
                verdicts.append(self._details(claim))
            else:
                candidates.append((len(verdicts), claim))
                verdicts.append((None, "unsupported"))
        for index, claim in self._close_in_meaning(candidates):
            checked, reason = self._details(claim)
            verdicts[index] = (checked, KEPT_BY_MEANING) if checked is not None else (None, reason)
        return verdicts

    def _details(self, claim: _Claim) -> tuple[CheckedBullet | None, str]:
        return _details(
            claim,
            self._aliases,
            self._utterance_text,
            self._vocabulary,
            self._nearby,
            self._near_prefix,
            self._titles,
            self._kinds,
        )

    def meaning_pair(self, bullet: NoteBullet) -> tuple[str, str] | None:
        """The (claim, what it cites) pair the meaning check scores; None when the bullet is
        empty or cites nothing valid."""
        claim, _ = _claim(bullet, self._aliases, self._utterance_text, self._user_notes)
        return None if claim is None else (claim.text, claim.source)

    def _close_in_meaning(
        self, candidates: Sequence[tuple[int, _Claim]]
    ) -> list[tuple[int, _Claim]]:
        if self._semantic is None or not candidates:
            return []
        try:
            scores = self._semantic.similarities([(c.text, c.source) for _, c in candidates])
        except LlmError as exc:  # never fails a note or an answer: the word check stands
            log.info("semantic_check_skipped", error=type(exc).__name__)
            return []
        threshold = self._semantic.threshold
        return [pair for pair, score in zip(candidates, scores, strict=True) if score >= threshold]


def check_note(
    draft: NoteDraft,
    *,
    aliases: Mapping[str, str],
    utterance_text: Mapping[str, str],
    template: Template,
    user_notes: str = "",
    semantic: SemanticCheck | None = None,
    people: Iterable[str] = (),
) -> CheckedNote:
    grounder = Grounder(
        aliases=aliases,
        utterance_text=utterance_text,
        user_notes=user_notes,
        semantic=semantic,
        people=people,
    )
    groups = [draft.summary, *(section.bullets for section in draft.sections)]
    # the whole note in one pass, so the meaning check is one batch
    verdicts = grounder.check_all([bullet for group in groups for bullet in group])
    reasons: Counter[str] = Counter()
    rescued = 0
    kept_groups: list[list[CheckedBullet]] = []
    start = 0
    for group in groups:
        kept_groups.append([])
        for checked, reason in verdicts[start : start + len(group)]:
            if checked is None:
                reasons[reason] += 1
                continue
            kept_groups[-1].append(checked)
            if reason == KEPT_BY_MEANING:
                rescued += 1
        start += len(group)
    summary = tuple(kept_groups[0])
    grouped: dict[str, list[CheckedBullet]] = {}
    given_titles: dict[str, str] = {}
    for section, kept_bullets in zip(draft.sections, kept_groups[1:], strict=True):
        grouped.setdefault(section.section_id, []).extend(kept_bullets)
        given_titles.setdefault(section.section_id, section.title)
    titles = {s.id: s.title for s in template.sections}
    order = [s.id for s in template.sections] + [sid for sid in grouped if sid not in titles]
    sections = tuple(
        CheckedSection(sid, titles.get(sid) or given_titles[sid], tuple(grouped[sid]))
        for sid in order
        if grouped.get(sid)
    )
    kept = len(summary) + sum(len(s.bullets) for s in sections)
    return CheckedNote(summary, sections, kept, sum(reasons.values()), dict(reasons), rescued)
