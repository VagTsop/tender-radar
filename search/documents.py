"""Reading the tender documents: text, cleaned, cut into chunks that keep their place.

This follows the course's pipeline — read, clean, chunk by sentence with
overlap — with four deviations, each of which was measured on this corpus
rather than assumed. They are marked DEVIATION below.

The corpus is 64 PDFs over 2,815 pages across 18 notices, and not one Word
file, so there is no read_docx here: Greek contracting authorities publish
PDF.
"""
import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
CORPUS = HERE.parent / "corpus"
DOCUMENTS = CORPUS / "documents"
NOTICES = CORPUS / "notices"

# DEVIATION 1: the course chunks at 800 with overlap 150. Measured here, a
# clause runs to a median of 385 characters but 30% of them pass 1,500, so the
# long ones — selection criteria, technical specifications, exactly the clauses
# a screening needs — are split whatever size is chosen. A wider overlap is
# what keeps the halves joined, and 250 is the smallest that covers two full
# sentences of Greek legal prose.
CHUNK_SIZE = 800
CHUNK_OVERLAP = 250

# The ESPD/ΕΕΕΣ is the bidder's own declaration form, the same boilerplate in
# every tender. It states no requirement, so indexing it would add 18 copies of
# one form to compete with the clauses that do.
SKIP_FILES = re.compile(r"espd|ΕΕΕΣ", re.IGNORECASE)

# Page numbers as Greek tenders write them, which is not only the course's form.
PAGE_NUMBER = re.compile(
    r"Σελίδα\s*\d+\s*(?:από|/)\s*\d+"      # Σελίδα 3 από 52
    r"|Σελίδα\s*\d+(?!\s*\w)"               # Σελίδα 6
    r"|^\s*-\s*\d+\s*-\s*$",                # - 3 -
    re.MULTILINE,
)


def read_pdf(path: Path) -> list[tuple[int, str]]:
    """Every page with its number, which is what a citation needs."""
    with pymupdf.open(path) as doc:
        return [(i + 1, page.get_text()) for i, page in enumerate(doc)]


def is_contents(text: str) -> bool:
    """A table of contents, which looks like clauses and answers nothing.

    DEVIATION 2: measuring clause length over the whole document gave a median
    of 168 characters, a figure produced almost entirely by contents entries
    rather than clauses. Dropping these pages moved the median to 385 and made
    the measurement mean what it claimed to.
    """
    return text.count("....") > 8


def clean_pages(pages: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Headers, page numbers, hyphenation and Unicode, as the lecture teaches.

    The repeated-line rule is the course's: a line on every page is furniture,
    not content. Here it removes 21 header lines across the corpus.
    """
    counts: dict[str, int] = {}
    for _, text in pages:
        for line in set(text.splitlines()):
            counts[line] = counts.get(line, 0) + 1

    repeated = {
        line for line, n in counts.items()
        if n == len(pages) and len(pages) > 1 and line.strip()
    }

    cleaned = []
    for number, text in pages:
        if is_contents(text):
            continue
        lines = [line for line in text.splitlines() if line not in repeated]
        text = "\n".join(lines)
        text = PAGE_NUMBER.sub(" ", text)
        # «αποκλει-\nστικά» → «αποκλειστικά». 265 of these across the corpus,
        # and each one hides a word from both the search and the reader.
        text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
        text = text.replace("\xad", "")
        text = re.sub(r"\s+", " ", text).strip()
        text = unicodedata.normalize("NFC", text)
        if text:
            cleaned.append((number, text))
    return cleaned


def sentences(text: str) -> list[str]:
    """Greek ends a sentence with «.», «;» or «·», and «;» is its question mark."""
    parts = re.split(r"(?<=[.;!·])(?<![0-9]\.)\s+", text)
    return [s for s in parts if s.strip()]


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Whole sentences, with the tail of one chunk repeated at the head of the next."""
    chunks: list[str] = []
    current: list[str] = []
    for s in sentences(text):
        if current and len(" ".join(current + [s])) > size:
            chunks.append(" ".join(current))
            keep: list[str] = []
            for prev in reversed(current):
                if len(" ".join([prev] + keep)) <= overlap:
                    keep.insert(0, prev)
                else:
                    break
            current = keep
        current.append(s)
    if current:
        chunks.append(" ".join(current))
    return chunks


def _local(element) -> str:
    return element.tag.split("}")[-1]


def buyer_of(notice: str) -> str | None:
    """The contracting authority, resolved through the reference that names it.

    A TED notice lists several organisations — the buyer, the central purchasing
    body, the EU publications office — and names a contact person too. So the
    buyer is not «the first Name in the file»: ContractingParty points at an id
    such as ORG-0001, and the Organizations section maps that id to a name.

    Only Company > PartyName > Name is read. The contact person is a private
    individual, and their name has no business in a search index.
    """
    path = NOTICES / f"{notice}.xml"
    if not path.exists():
        return None
    root = ET.parse(path).getroot()

    wanted = None
    for element in root.iter():
        if _local(element) != "ContractingParty":
            continue
        for child in element.iter():
            # ORG-0000 is the publications office, present in every notice.
            if (_local(child) == "ID" and child.text
                    and child.text.strip().startswith("ORG")
                    and child.text.strip() != "ORG-0000"):
                wanted = child.text.strip()
                break
        if wanted:
            break
    if not wanted:
        return None

    for org in root.iter():
        if _local(org) != "Organization":
            continue
        ids = [c.text.strip() for c in org.iter()
               if _local(c) == "ID" and c.text and c.text.strip().startswith("ORG")]
        if wanted not in ids:
            continue
        for company in org.iter():
            if _local(company) != "Company":
                continue
            for party in company.iter():
                if _local(party) != "PartyName":
                    continue
                for name in party.iter():
                    if _local(name) == "Name" and name.text and name.text.strip():
                        return name.text.strip()
    return None


def cpv_of(notice: str) -> str | None:
    """The main CPV code, which is the one filter a buyer actually asks by."""
    path = NOTICES / f"{notice}.xml"
    if not path.exists():
        return None
    root = ET.parse(path).getroot()
    for element in root.iter():
        if element.tag.split("}")[-1] == "MainCommodityClassification":
            for child in element.iter():
                if child.tag.split("}")[-1] == "ItemClassificationCode" and child.text:
                    return child.text.strip()
    return None


def documents_of(notice: str) -> list[Path]:
    """The tender's own documents, without the bidder's declaration form."""
    folder = DOCUMENTS / notice
    if not folder.is_dir():
        return []
    return [p for p in sorted(folder.glob("*.pdf")) if not SKIP_FILES.search(p.name)]


def load_chunks(path: Path, notice: str, buyer: str | None = None,
                cpv: str | None = None, size: int = CHUNK_SIZE,
                overlap: int = CHUNK_OVERLAP) -> list[dict]:
    """One document, cleaned and cut, with everything a citation or filter needs.

    DEVIATION 3: the course stores source and place. This stores the notice as
    well, and the buyer and CPV beside it. Two passages in this corpus are
    identical character for character and belong to different municipalities,
    because Greek tenders are built from one official template — so the text
    cannot say which tender it came from and only the metadata can. The buyer
    is also the filter the obvious question needs: «what does Δήμος X ask for»
    should never search Δήμος Y.
    """
    chunks = []
    for page, text in clean_pages(read_pdf(path)):
        for n, piece in enumerate(chunk_text(text, size, overlap)):
            chunks.append({
                "id": f"{notice}|{path.name}|{page}|{n}",
                "text": piece,
                "notice": notice,
                "source": path.name,
                "page": page,
                "buyer": buyer or "",
                "cpv": cpv or "",
            })
    return chunks


def load_notice(notice: str, size: int = CHUNK_SIZE,
                overlap: int = CHUNK_OVERLAP) -> list[dict]:
    """Every document of one tender, which is the unit that gets replaced.

    DEVIATION 4: the course deletes a document's old chunks by file name before
    re-adding it. A Greek tender is amended by publishing a further document —
    this corpus already holds one «Αίτημα διευκρινίσεων» — so the unit that
    goes stale is the notice, not the file. ingest.py deletes by notice.
    """
    buyer = buyer_of(notice)
    cpv = cpv_of(notice)
    return [c for path in documents_of(notice)
            for c in load_chunks(path, notice, buyer, cpv, size, overlap)]


def notices_with_documents() -> list[str]:
    if not DOCUMENTS.is_dir():
        return []
    return sorted(p.name for p in DOCUMENTS.iterdir() if p.is_dir() and documents_of(p.name))
