"""Citation keys for retrieval and comparison. A shared key never proves equivalence."""

import re

TTL = 4 * 60 * 60
ARCHIVE = re.compile(
    r"(?:arxiv[: ]+|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})(?!\d)", re.I
)
DOI = re.compile(r"\b10\.\d{4,9}/[-._;()/:a-z0-9]+", re.I)
ZENODO = re.compile(r"(?:https://doi\.org/)?10\.5281/zenodo\.(\d{1,14})", re.I)
RECORD = re.compile(r"https://zenodo\.org/records/(\d{1,14})/?", re.I)
ARXIV = re.compile(
    r"(?:(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/|arxiv:|(?:https?://doi\.org/)?10\.48550/arxiv\.))?"
    r"(\d{4}\.\d{4,5})(v\d+)?(?:\.pdf)?",
    re.I,
)


def deposit(value):
    match = ZENODO.fullmatch(value) or RECORD.fullmatch(value)
    return match[1] if match else None


def publication(value):
    """Preserve versions and fragments, including unrecognized case-sensitive URLs."""
    base, _, locator = value.strip().partition("#")
    if match := ARXIV.fullmatch(base):
        return "arxiv:" + match[1], (match[2] or "").lower(), locator
    if number := deposit(base):
        return "zenodo:" + number, "", locator
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", base, flags=re.I)
    if DOI.fullmatch(doi):
        return "doi:" + doi.casefold(), "", locator
    return base, "", locator


def reference(value, *, spec=None, statement=None):
    """Keep exact local mathematics beside the bibliographic locator."""
    publication_id, version, locator = publication(value)
    spec = spec or {}
    return dict(
        publication=publication_id,
        version=version,
        locator=locator,
        number=spec.get("tag", "").split()[-1] if spec.get("tag") else "",
        part=spec.get("part"),
        statement=statement,
    )


def identity(value):
    key = "".join(value.casefold().split())
    # Strip only a publication version. Preserve every mathematical subpart.
    key = re.sub(
        r"^(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/|arxiv:)(?=\d{4}\.\d{4,5})",
        "",
        key,
    )
    return re.sub(r"^(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?(?=#|$)", r"\1", key)


def revision(text):
    """Only a version explicitly attached to a public citation qualifies."""
    match = ARCHIVE.search(text)
    if match and (
        version := re.match(r"v[0-9]+(?![a-z0-9])", text[match.end() :], re.I)
    ):
        return match[1] + version[0].lower()
    return None


def query_key(source, terms):
    """Canonicalize explicit conjunctions and DOI filters. Keep ranked phrase order."""
    words = tuple(" ".join(t.casefold().split()) for t in terms)
    if source in ("Zenodo", "DataCite") or (
        source == "OpenAlex" and all(re.fullmatch(r"\d{4}\.\d{4,5}", t) for t in terms)
    ):
        words = tuple(sorted(set(words)))
    return source, words
