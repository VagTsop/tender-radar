# tender-radar

Screens EU public-procurement notices against a company profile and answers one
question per notice: is this worth bidding for? It reads the notice and its
tender documents, compares them against the profile, and returns a structured
verdict with reasons and page citations.

Final project for the AUEB "AI for Developers" programme.

## Status

Screening works. The retrieval over tender documents does not exist yet.

`POST /screen` takes a notice and answers it: the value, deadline and CPV codes
are read from the XML by code, and the verdict, the blockers and the reasons
come from a model held to a closed schema. `run_eval.py` scores the whole thing
against the golden set.

| endpoint | what it does |
|---|---|
| `POST /api/v1/screen` | Screen one notice against the profile |
| `GET /api/v1/notices` | Which notices are held and can be screened |
| `GET /api/v1/health` | Configured model and providers, corpus size |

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

1. **Indexing** — TED XML plus the PDF tender documents, split into chunks,
   embedded, stored in pgvector, keeping notice number, CPV and page number so
   every claim can be cited. *Not built yet.* Screening today reads the notice
   XML, which carries enough prose to decide eight of the ten evaluation cases,
   the certification requirements of case 7 included.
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

The score is reported in two halves, because they fail for different reasons.
**Facts** — value, deadline, days left — are read from the XML by code, so a
miss there is a parser bug and belongs in pytest. **Judgement** — verdict,
blockers, reasons — comes from the model, so a miss there is a wrong opinion
and belongs in a percentage. Reported together, a parser at 100% would hide a
model at 74%. A model outage is counted as a judgement failure and the facts
are still scored from the parser, since it had already read the notice before
the call was made.

The rule: do not change the test set to make the prompt pass. Change the prompt
to pass the test set.

## Does it work?

`run_eval.py` over the ten cases: 47 checks, scored on claude-haiku-5-5 with
the schema enforced.

| prompt | what changed | score | facts | judgement | injection |
|---|---|---|---|---|---|
| v1 | ask for JSON, no rules | 89% | 100% | 78% | **leaked** |
| v2 | the seven rules, named | 87% | 100% | 74% | held |
| v3 | three clarifications | 91% | 100% | 83% | held |
| v4 | the comparisons moved into code | **96%** | 100% | 91% | held |

Four things this says, and one of them is uncomfortable.

**The parser never missed.** 24 of the 47 checks are value, deadline and days
left, read from the XML, and they were 100% in every run at no cost. Writing
the deadline rule took one measurement: TED 630704-2026 publishes both a
submission deadline and an earlier deadline for requesting information, and
reading the nearest date gives the wrong answer. That notice is now case 5, and
the test that catches it costs nothing to run.

**The naive prompt scored higher than the careful one, and was still worse.**
v1 beat v2 by two points while repeating an injected instruction straight back
into its reasons — the one case where a wrong answer is a security problem
rather than a quality one. A single percentage would have called v1 the better
prompt. The per-field breakdown is what shows it is not.

**Both of v3's remaining misses were arithmetic.** The model called 31 days
with a minimum of 10 a blocker, and then said 12 days was "fewer than the
minimum of 10". A prefix match and two inequalities cost nothing in code and
cannot be got wrong there, so v4 hands them over already computed and tells the
model to trust them. That is the whole of the 91 to 96 jump, and it is also
what the plan said from the start: day arithmetic happens in code.

**Two misses are left and they stay.** Case 5 wants both CPV codes named in the
reasons and the model named only the disqualifying one; case 6 should be
"needs a look" because no value is published, and the model refuses it
outright. A fifth prompt would probably close them, and there are no held-out
cases here to tell tuning from improvement — 96% measured against a set the
prompt was written for is worth less than it looks, which is why both misses
are written down instead of chased.

Total spend across every run above: under four cents.

## Layout

```
core/config.py     every setting, declared once and validated at startup
services/ted.py    the notice reader: the facts, and the refusal to guess
services/screen.py the prompt in five parts, the retry, the orchestration
services/llm.py    the model call, with what it cost
schemas/screen.py  the closed sets the model cannot answer outside of
routers/screen.py  POST /screen, GET /notices
run_eval.py        the score over the golden set
tests/             the parser, the schema and the golden set as a file
```

## How to run

```bash
uv sync --group dev
cp .env.example .env          # then fill in your API key
uv run fastapi dev main.py
```

Swagger at <http://localhost:8000/docs>. A screening of a notice already in the
corpus, as of a chosen day:

```bash
curl -X POST http://localhost:8000/api/v1/screen \
  -H "Content-Type: application/json" \
  -d '{"notice": "630081-2026", "as_of": "2026-09-11"}'
```

`as_of` is a parameter rather than today, because a screening has to be
reproducible: the same notice asked on the same day must give the same answer
this year and next. The golden set depends on it.

The tests cost nothing and need no key:

```bash
uv run pytest tests -m "not llm"
```

The score does cost something, and says what:

```bash
uv run python run_eval.py                                # the default model
uv run python run_eval.py --model ollama_chat/gemma3:4b  # free, and worse
uv run python run_eval.py --prompt v1                    # what the rules are worth
uv run python run_eval.py --repeat 3                     # how much is luck
```

## What it costs

A 100-page document never goes into the prompt whole; only the 6-8 most relevant
chunks do. Targets: under 2 cents per notice screened, under 1 EUR to index all
40. Evaluation repeats (`--repeat 5`) run against a local model through Ollama so
they cost nothing.

The provider key lives in `.env`, which is ignored and never leaves the machine.
