"""Reading a TED notice: the facts that need no model.

A notice publishes its value, its deadline and its CPV codes in named XML
elements. Extracting them with code is exact, free and cannot hallucinate, so
nothing here asks a model anything. The model is given these facts and the
notice's prose, and is asked only for the judgement — which is the one part
that cannot be computed.

This is the lecture's "cheapest check that suffices" applied one level earlier:
the cheapest *mechanism* that suffices per field.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from core.config import settings

# The notice's prose, capped. The largest notice in the corpus carries about
# 19,500 characters of description, so this cap is not reached today; it is here
# so one unusual notice cannot quietly send a far larger prompt than the rest.
MAX_TEXT = 40_000

# The lists a notice's type can be published under. Checked against the
# whole corpus: 23 notices use "competition", 14 "result" and 2
# "cont-modif", which is all 39 of them.
TYPE_LISTS = {"competition", "result", "cont-modif"}


class UnreadableNotice(Exception):
    """The input cannot be read, so no screening may be produced.

    The honest answer to an unreadable document is "I do not know", not a
    screening built on nothing. Raising here is what stops a verdict from
    being invented: the endpoint turns this into an error, and the golden set
    asserts that no Screening object comes back.
    """

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class NoticeFacts:
    """What the XML states outright. Every field is read, never inferred."""

    notice_id: str
    notice_type: str
    cpv_main: str | None
    cpv_additional: tuple[str, ...]
    lots: int
    budget_eur: float | None
    deadline: date | None
    text: str

    @property
    def is_award(self) -> bool:
        """An award notice: the procedure is over, so there is no deadline."""
        return self.notice_type.startswith("can")

    def days_left(self, as_of: date) -> int | None:
        """Days from as_of to the deadline, or None when there is none.

        as_of is a parameter rather than today(), because a screening has to be
        reproducible: the same notice asked on the same date must give the same
        number, this year and next.
        """
        if self.deadline is None:
            return None
        return (self.deadline - as_of).days

    def cpv_codes(self) -> tuple[str, ...]:
        main = (self.cpv_main,) if self.cpv_main else ()
        return main + self.cpv_additional


def resolve(notice: str) -> Path:
    """A notice reference to a file: a TED id, or a path inside the repo.

    The endpoint takes ids because that is what a user holds. The golden set
    takes paths because two of its inputs are crafted files that live outside
    corpus/notices and are marked as fabricated.
    """
    candidate = settings.notices_dir / f"{notice}.xml"
    if candidate.is_file():
        return candidate
    direct = Path(notice)
    if not direct.is_absolute():
        direct = settings.profile_path.parent / notice
    if direct.is_file():
        return direct
    raise UnreadableNotice("notice_not_found", f"No notice for {notice!r}")


def _text_of(elements: list[ET.Element]) -> list[str]:
    return [e.text.strip() for e in elements if e.text and e.text.strip()]


def _amounts(root: ET.Element, tag: str) -> list[float]:
    out = []
    for e in root.iter():
        if e.tag.endswith("}" + tag) and e.text:
            try:
                out.append(float(e.text.strip()))
            except ValueError:
                continue
    return out


def _parent_map(root: ET.Element) -> dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in parent}


def read_notice(path: Path) -> NoticeFacts:
    """Parse a notice. Raises UnreadableNotice for anything that is not one."""
    if path.suffix.lower() == ".pdf":
        _refuse_pdf(path)

    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise UnreadableNotice("unreadable_document",
                               f"{path.name} is not valid XML: {exc}") from exc

    parents = _parent_map(root)

    # The notice type says whether this is a call for tenders (cn-) or an award
    # notice (can-). Which list it is published under depends on what kind it
    # is, and all three appear in this corpus: a call under "competition", a
    # result under "result", and a modified contract under "cont-modif". Reading
    # only the first of those leaves every award notice with no type at all.
    notice_type = ""
    for e in root.iter():
        if e.tag.endswith("}NoticeTypeCode") and e.get("listName") in TYPE_LISTS:
            notice_type = (e.text or "").strip()
            break

    main, additional = None, []
    for e in root.iter():
        if not e.tag.endswith("}ItemClassificationCode"):
            continue
        code = (e.text or "").strip()
        holder = parents.get(e)
        kind = holder.tag.split("}")[-1] if holder is not None else ""
        if kind == "MainCommodityClassification":
            main = main or code
        elif code not in additional and code != main:
            additional.append(code)

    # The submission deadline, named as such. Taking the earliest of every
    # EndDate in the file would be wrong: the same notice also carries the
    # deadline for requesting additional information and the end of the planned
    # contract period, and in TED 630704-2026 the information deadline is ten
    # days earlier than the one that matters.
    deadlines = []
    for e in root.iter():
        if not e.tag.endswith("}EndDate") or not e.text:
            continue
        holder = parents.get(e)
        if holder is not None and holder.tag.endswith("}TenderSubmissionDeadlinePeriod"):
            deadlines.append(date.fromisoformat(e.text.strip()[:10]))

    # A call for tenders publishes an estimate; an award notice publishes what
    # was actually awarded. Of several estimates the largest is the overall one,
    # because a lot's estimate is part of it.
    amounts = (_amounts(root, "EstimatedOverallContractAmount")
               or _amounts(root, "TotalAmount")
               or _amounts(root, "PayableAmount"))

    names = [e for e in root.iter() if e.tag.endswith("}Name")]
    descriptions = [e for e in root.iter() if e.tag.endswith("}Description")]
    text = "\n\n".join(dict.fromkeys(_text_of(names) + _text_of(descriptions)))

    return NoticeFacts(
        notice_id=path.stem,
        notice_type=notice_type,
        cpv_main=main,
        cpv_additional=tuple(additional),
        lots=sum(1 for e in root.iter() if e.tag.endswith("}ProcurementProjectLot")),
        budget_eur=max(amounts) if amounts else None,
        deadline=min(deadlines) if deadlines else None,
        text=text[:MAX_TEXT],
    )


def _refuse_pdf(path: Path) -> None:
    """A PDF is only readable if it has a text layer. Most scans do not.

    This checks rather than assumes: a scan and a born-digital PDF look the
    same from the outside, and the difference decides whether a screening is
    possible at all.
    """
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise UnreadableNotice(
            "unreadable_document",
            f"{path.name} is a PDF and pypdf is not installed",
        ) from exc

    try:
        pages = PdfReader(str(path)).pages
        extracted = "".join((p.extract_text() or "") for p in pages)
    except Exception as exc:
        raise UnreadableNotice("unreadable_document",
                               f"{path.name} could not be opened: {exc}") from exc

    if len(extracted.strip()) < 20:
        raise UnreadableNotice(
            "unreadable_document",
            f"{path.name} has no text layer: {len(extracted.strip())} characters "
            f"in {len(pages)} page(s). It needs OCR before it can be screened.",
        )
    raise UnreadableNotice(
        "not_a_notice",
        f"{path.name} has text but is a document, not a TED notice. Screening "
        f"reads notices; documents are for the retrieval step.",
    )
