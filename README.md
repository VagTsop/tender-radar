# tender-radar

Screens EU public-procurement notices against a company profile and answers one
question per notice: is this worth bidding for? It reads the notice and its
tender documents, compares them against the profile, and returns a structured
verdict with reasons and page citations.

Final project for the AUEB "AI for Developers" programme.

## Status

Scope and evaluation set only. No application code yet.

- `profile.json` — the comparison baseline
- `eval_cases.json` — the golden set: 10 cases, 5 of them hard, every one with
  its input in the repo
- `corpus/notices/` — 39 real TED notices, the course corpus
- `corpus/documents/` — the tender documents, gitignored: 18 notices so far,
  80 PDFs, 3,285 pages
- `corpus/esidis_map.tsv` — which ΕΣΗΔΗΣ auction a notice belongs to
- `docs/project_scope.docx` — the scope handed in for the course, in Greek: the
  problem, the ten tests and the limits, as submitted
- `corpus/crafted/` — two fabricated inputs, each marked as such: a notice with
  an injected instruction, and a PDF with no text layer

## What it does

1. **Indexing** — TED XML plus the PDF tender documents of 30-50 notices, split
   into chunks, embedded, stored in pgvector, keeping notice number, CPV and
   page number so every claim can be cited.
2. **Company profile** — CPV families, budget range, certifications and the
   minimum days to deadline, as structured input. Without it there is nothing
   to compare a notice against.
3. **`POST /screen`** — notice plus profile in, structured verdict out.
4. **`search_tenders(cpv, country, date_from)`** — the model calls the TED API
   itself to find new notices.
5. **`days_until(deadline)`** — day arithmetic happens in code, not in the model.

Both tools are read-only. The service proposes; a person decides. It does not
submit a bid, send mail, price the work, or run OCR.

## Data

[TED](https://ted.europa.eu), the EU's procurement journal, published for reuse.
Search API at `api.ted.europa.eu/v3/notices/search`, anonymous, no key.

A three-month window for Greece in CPV 72 and 48 returns **356 notices** —
measured, not estimated. That is tens of thousands of pages, so the course
corpus is 30-50 of them.

The XML notices are small and openly licensed, so they are committed: the
evaluation has to be reproducible by someone else. The PDF tender documents are
not, and `corpus/documents/` is ignored.

TED does not serve those documents. They are public on ΕΣΗΔΗΣ without an
account, but behind an Oracle ADF postback with no URL, so they cannot be
fetched with an HTTP client: a browser has to click. Of the 39 notices, 23 are calls for tenders and 16 are award notices: the
procedure is over and there is nothing to bid for, which is why they carry no
deadline. Tender documents are held for 20 of the 23 calls. The three that are
missing are not reachable: ΑΔΜΗΕ runs its own portal, and the other two have no
matching procedure in ΕΣΗΔΗΣ Προμήθειες at all.

Only 11 of the 39 notices
carry an auction id at all, and two of those eleven lead to a missing page, so
`corpus/esidis_map.tsv` records how each id was found. The rest have to be
found by searching ΕΣΗΔΗΣ for the buyer, and matched on budget — with care,
because TED publishes the total including options while ΕΣΗΔΗΣ publishes the
base, and a notice that covers several lots matches only the sum of them.

An id shown as `497012,1` carries a lot suffix, and the URL needs it: without
the comma the portal answers PageNotFound.

Of the 80 PDFs collected so far, 77 carry a text layer and 3 are scans: 30 and
84 characters a page, against roughly 640 for a normal one. Both belong to
628490-2026. So a scanned tender document is not a hypothetical — it is about
4% of this corpus, which is why `unreadable_document` is a case in the golden
set rather than an afterthought. They also run longer
than first assumed: the tender document alone is 98 to 255 pages, and a notice
averages 212 once its clarifications are counted.

The only personal data in a notice is the name of the contracting authority and
of whoever signed, inside a published document. No anonymisation is needed, and
no internal or confidential data is used.

## Evaluation

`eval_cases.json` holds one object per case: the input file, the expected
values, and **which kind of check each field gets** — `exact` for closed values
and numbers, `rule` for a substring or format, `schema` for the error path. All ten
cases carry their input: eight of the notices in the corpus, and two
fabricated files.

Each case carries `as_of`, the notice's publication date, because `days_left` is
counted from there. Counted from today, every expected value would rot within a
fortnight.

Two invariants the set encodes: a non-empty `blockers` list rules out a
`ταιριάζει` verdict, and an unreadable document produces an error rather than a
guess. One case has no answer other than "I don't know".

The rule: do not change the test set to make the prompt pass. Change the prompt
to pass the test set.

## How to run

Not runnable yet. Planned: `docker compose up`, then `POST /screen` with a
notice id, with Swagger at `/docs`.

## What it costs

A 100-page document never goes into the prompt whole; only the 6-8 most relevant
chunks do. Targets: under 2 cents per notice screened, under 1 EUR to index all
40. Evaluation repeats (`--repeat 5`) run against a local model through Ollama so
they cost nothing.

The provider key lives in `.env`, which is ignored and never leaves the machine.
