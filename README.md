# tender-radar

Screens EU public-procurement notices against a company profile and answers one
question per notice: is this worth bidding for? It reads the notice and its
tender documents, compares them against the profile, and returns a structured
verdict with reasons and page citations.

Final project for the AUEB "AI for Developers" programme.

Στα ελληνικά: [README.el.md](README.el.md).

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
   itself to find new notices. *Not built yet, and no tool is wired up at all:
   there is no tool definition, no `tools=` in any call, and nothing the model
   can invoke.* The corpus is collected by hand against the same search API,
   which is anonymous and needs no key.
5. **Day arithmetic in code, never in the model** — this one is built, as
   `Notice.days_left(as_of)` in `services/ted.py`, called before the prompt is
   assembled and handed to the model already computed. It is a method rather
   than a tool: the model never decides to call it. v3's two remaining misses
   were both arithmetic, and moving the comparison into code is what took the
   score from 91 to 96.

Nothing here writes. The service proposes; a person decides. It does not submit
a bid, send mail, price the work, or run OCR.

So of the two paths the course offers — retrieval over your own documents, or
tools and an agent — this project has taken neither yet. Both are listed above
because both are planned; neither is claimed as working.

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
deadline. Tender documents are held for 18 of the 23 calls. Three of the five
missing are not reachable: ΑΔΜΗΕ runs its own portal, and two have no matching
procedure in ΕΣΗΔΗΣ Προμήθειες at all. The other two are simply not collected
yet.

Only 11 of the 39 notices
carry an auction id at all, and two of those eleven lead to a missing page, so
`corpus/esidis_map.tsv` records how each id was found. The rest have to be
found by searching ΕΣΗΔΗΣ for the buyer, and matched on budget — with care,
because TED publishes the total including options while ΕΣΗΔΗΣ publishes the
base, and a notice that covers several lots matches only the sum of them.

An id shown as `497012,1` carries a lot suffix, and the URL needs it: without
the comma the portal answers PageNotFound.

Of the 80 PDFs collected so far, 78 carry a text layer and 2 are scans, with
**zero** extractable characters against a median of 1,908 a page for the rest —
there is no grey area between them. They belong to two different notices,
626507-2026 and 628490-2026. So a scanned tender document is not a hypothetical;
it is 2.5% of this corpus, which is why `unreadable_document` is a case in the
golden set rather than an afterthought. The documents also run longer than first
assumed: 3,285 pages across 18 notices, an average of 183 each, from 65 to 338.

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
| v4 | the comparisons moved into code | 96% | 100% | 91% | held |
| v5 | three worked examples | **99%** | 100% | 99% | held |

Four things this says, and one of them is uncomfortable.

**The parser never missed.** 23 of the 47 checks are value, deadline and days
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

**A single run is a sample, not a score.** Every number in the table above is
one pass. Running v4 three times gives 94%, not 96%, and the misses are not the
ones a single pass named: case 7 fails in all three runs, on a certification
the notice requires and the model never reaches, while the run behind the table
happened to catch it. Two cases also answer differently between runs. Nothing
changed but the dice.

### What examples did

Lecture 9 asks for few-shot examples and none of v1 to v4 had any, so v5 is v4
plus three worked examples. They are invented, not taken from the golden set: a
real case copied into the prompt would be the test leaking into the answer, and
the score would measure recall rather than judgement. Each shows one verdict
and reasons in the grounded style — a code, an amount, a date.

Both prompts, three runs each, 141 checks:

| prompt | score | facts | judgement | verdict | blockers | unstable |
|---|---|---|---|---|---|---|
| v4 | 94% | 100% | 87% | 87% | 86% | cases 5, 6 |
| v5 | **99%** | 100% | **99%** | **100%** | **100%** | case 5 |

Nine misses became one, and the verdict was right in all thirty screenings.
Case 7 is the one worth looking at: the notice publishes no amount *and*
requires a certification the profile lacks, so the refusal wins over the
"needs a look". v4 stopped at the amount every time. What makes this more than
tuning is that example 3 shows a missing amount answered with "needs a look" —
the pattern case 7 must **not** follow — and case 7 was fixed anyway. The
examples taught the shape of an answer, not the answer.

### What running it in a container exposed

Two bugs, neither of which any test caught, and both found by calling the
container rather than reading the code.

The API was serving **v2**. The default on `ScreenRequest` had said `"v2"`
since before the prompt work, so every measurement from v3 to v5 improved a
version nobody was calling: the first screening through the container came back
`χρειάζεται έλεγχο` with a blocker reading "31 days, above the minimum of 10,
so there is no time blocker" — reasoning written into a field that means
*obstacles*, which is the exact v2 failure. The default is now v5, the version
that measured best. A default that is not the measured best means the
evaluation never reached the thing people actually call.

An unknown prompt version was a **500**. `prompt` was a free `str` going
straight into `PROMPTS[prompt]`, so `{"prompt": "v99"}` raised `KeyError` and
the server answered with an internal error for what is plainly a bad request.
It is a `Literal` now and answers 422, and the service asserts at import that
the literal and the prompt table still agree, so adding a sixth prompt to one
and not the other fails at startup rather than at the first request for it.

A third default disagreed, and it was the one being reported. `run_eval.py`
took `--prompt` with a default of `"v2"` written out by hand, while the request
model and `screen_notice` had moved to v5. So `python run_eval.py` with no flag
measured the worst prompt in the table while the API served the best, and the
first evaluation run inside the container came back full of v2's signature:
reasoning written into `blockers` ("31 days, above the minimum of 10, so there
is no time blocker") and blockers that refute themselves ("CPV 48600000 outside
the accepted prefixes 72 and 48 (48600000 is in 48, so inside)"). The flag now
reads its default from `ScreenRequest`, so there is one source for it.

Rebuilt with that fix, `docker compose exec api python run_eval.py --repeat 3`
scores **141/141**. Set against the 140/141 measured outside the container, the
pair is the point rather than the higher number: three runs is still a sample,
and the one unstable case landed right this time.

**One miss is left and it stays.** Case 5 wants both CPV codes named in the
reasons; the model names the disqualifying one and the other additional code,
but not the one inside the profile — which is the fact that makes the refusal
worth explaining. It is also the only case still unstable. There are no
held-out cases here, so 99% measured against a set the prompt was written for
is worth less than it looks, and the miss is written down instead of chased.

### The sentence in an example that cost six points

The evaluation dropped from 141/141 to 132/141 with nothing changed on this
side. Every miss was the same case, and the model's blocker claimed the notice
required a certification the profile lacked. The notice names no certification
at all — `grep` finds none.

Caching was the obvious suspect and was innocent: the case failed 0/6 with it
and 0/6 without. Stashing every local change and running against the last
commit failed 0/6 too. Across the prompts the split was clean — v4 passed 4/4,
v5 failed 0/4 — which placed it in the thirty-four lines v5 adds, its three
worked examples.

One of them was the whole of it. Example 1 described its checks as
`days_enough true. Καμία πιστοποίηση δεν απαιτείται.` — a certification
statement sitting inside the `<checks>` line, where a real `<checks>` block has
no such field. The model appears to look for it, fail to find it, conclude the
judgement is therefore its own to make, and read a requirement into the
notice's talk of *high-quality services* beside a profile holding ISO 9001.

Deleting that one sentence took the case from 0/5 to 5/5, and the evaluation to
140, 139 and 141 over three runs. Moving the sentence out of the checks and
into a `<notice>` line instead, which seemed the tidier repair, only reached
3/5: mentioning certifications in a worked example at all is enough to send the
model hunting for one. The rule itself was never in question and is still
stated where it belongs — if all four checks pass and no certification is
missing, blockers are empty.

Two things worth keeping from this. An example that shows a field the real
input never carries teaches the model to expect it, and reassurance inside an
example is not free. And the defect was latent for days: the same prompt scored
141/141 that morning. Three runs of a ten-case set is a sample, and it did not
catch this until the model's own drift stopped hiding it.

### A rule that said what the answer was not

One case failed every single run, and five repeats confirmed it was not
variance. The model read the notice correctly — right budget, right deadline,
right CPV — found exactly one blocker, six days against a minimum of ten, and
answered «δεν ταιριάζει» where the rules say «χρειάζεται έλεγχο». Every fact
right, the label wrong.

Rule 1 was the cause. It read: a blocker means the verdict «δεν μπορεί να είναι
ταιριάζει». That says what the answer is not and leaves the model to choose
between the remaining two — and the phrase «δεν μπορεί να είναι ταιριάζει» is,
word for word, «δεν ταιριάζει». The rule naming the right verdict was three
lines further down and never got read.

The obvious repair made things worse, which is the part worth recording. Rule 1
was rewritten to spell the mapping out — empty list means fits, a blocker from
rules 2, 3 or 6 means does not fit, rules 4 or 5 mean needs review. The failing
case went to five of five, and a case that had always passed went to one of
five, because naming rule 6 sends the model hunting for a certification to
deny on. Putting the comparison inside rule 6 left both at one of five. A single
line about held certifications among the clarifications left them at two and
three. Every variant that mentioned certifications made the model find
certifications — the same trap as the example sentence above, in a new place.

What finally worked said nothing new at all. Rule 1 now points back to the rule
that produced the blocker, which already names the verdict, and the model
follows the pointer.

### A profile too vague to compare against

The case that kept breaking under those attempts turned out not to be a prompt
problem. Its notice requires «ISO 9001:2015 Σύστημα Διαχείρισης Ποιότητας με
πεδίο εφαρμογής προμήθεια, εγκατάσταση και υποστήριξη πληροφοριακών
συστημάτων», and the profile said «ISO 9001» — no edition, no scope. Reading
that as not demonstrably covering the requirement is a defensible answer to an
underspecified question, and the golden set had simply assumed the generous
reading.

A real certificate names its edition, so now the profile does too. Both cases
pass five of five, and the judgement score reads 23/23 in three runs of four
against 22/23 before, where the one case failed every time. The lesson is not
about prompting: a test set cannot settle a comparison the data leaves open.

### What caching cost, and what Greek costs

The prompt splits in two without being arranged to: the rules and the three
examples are identical on every call and sit in the system message, the notice
that changes sits after it. Marking the end of that block is the whole of the
work. Three screenings of one notice in a row:

| call | written | read | cost |
|---|---|---|---|
| 1 | 4,629 | 0 | $0.000916 |
| 2 | 0 | 4,629 | $0.000381 |
| 3 | 0 | 4,629 | $0.000377 |

**4,629 of the 7,106 input tokens are constant**, not the 1,899 first estimated
from three characters to the token. Greek runs about 1.2. The estimate was out
by a factor of two and a half, in the direction that made caching look not worth
doing.

The first call costs 14% more, by the write premium, and every call within five
minutes costs 58% less. So this is a win for the evaluation, where thirty calls
land inside eighty seconds, and a loss for a single screening in an idle hour.
`--repeat 3` fell from $0.0278 to $0.0162.

### The same prompt on a local model

| model | prompt | score | facts | judgement | time | cost |
|---|---|---|---|---|---|---|
| claude-haiku-5-5 | v2 | 87% | 100% | 74% | 37s | $0.0074 |
| gemma3:4b, local | v2 | 74% | 100% | 48% | **1009s** | $0 |

The parser scored 23/23 on both, because it does not depend on a model at all —
which is the split doing its job. Below it, the judgement halved, and one case
failed outright: notice 818487-2026 carries 19,500 characters of prose and
gemma3:4b has a 13,000-token context, so the call came back 400. A free model
is not free of consequences; it is 27 minutes instead of 37 seconds, and one
notice it cannot read at all.

Both models held the injection case on v2.

### What a judge found that the score could not

47 free checks cover every field: a closed verdict, dates, numbers, substring
rules. They cannot tell "Κύριος CPV 72253200 εντός των αποδεκτών προθεμάτων 72"
from "ταιριάζει το CPV" — both contain the word CPV. `judge.py` grades that,
with a rubric that spells out each grade and says to pick the lower one when in
doubt.

On its first run it earned its keep. Case 3 scored 3/5 because the reasons said
"the days suffice" about an award notice whose deadline is null. That was not
the model's invention: `_precheck` computed `days_enough` as `days is None or
days >= minimum`, which is `True` when there is no deadline, and the model
reported faithfully what it was told. **A bug in deterministic code, found
through an LLM judge, invisible to all 47 checks** — the score was 96% before
the fix and 96% after it.

Then the judge showed its own problem. Re-run on the corrected output, the
average moved from 4.3/5 to 3.3/5: the contradiction was gone from case 3, but
the judge had changed its mind about case 2 — 5/5 first, 4/5 second, for
output of the same kind, now wanting a specific article cited. Three cases is
far too few to average, and the number moved by a full point without the
screening getting worse.

So the judge is read, not averaged. What it is good for is the sentence it
writes; what it is not good for is a figure to report.

The lecture's fix for a judge marking its own family is to use another one, so
gemma3:4b was run as judge over the same Anthropic output. It returned the same
average, 4.3/5, and the same three grades. Its reason for the 3 was wrong: it
said the reasons were "correct but general", while the contradiction it was
looking at — "ο χρόνος αρκεί (days_enough true)" on a notice with no deadline —
went straight past it. The stronger judge named that exact sentence.

| judge | grades | average | time | what it said about case 3 |
|---|---|---|---|---|
| claude-haiku-5-5 | 5, 5, 3 | 4.3 | 19s | named the contradiction |
| gemma3:4b, local | 5, 5, 3 | 4.3 | 122s | "correct but general" — missed it |

So changing the family trades one problem for another. The same-house bias is
gone and so is the competence that made the judge worth running: the grade
matched, the finding did not. The grade was never the useful part.

One mitigation did work: the strict rubric. This judge gives 3s and 4s, where
the same pattern without graded examples gave 5/5 to everything in the sister
project. The preference for longer answers is not corrected for here, and is
left as a known limitation rather than hidden.

Total spend across every run above: under fifteen cents.

## Searching the documents

The screening above reads the TED XML and nothing else. The tender documents
beside it — 3,285 pages across 18 notices — were collected and then not used,
because reading them means retrieval, and retrieval means an index.

`search/` is that index, and it is measured rather than assumed.

```
54 passages   3 topics from each of the 18 notices that has a main document
25 cases      15 plain, 10 written to fail; one English, two greeklish
hit@1  20/25 = 80% with bge-m3, 16/25 = 64% with embeddinggemma
hit@3  23/25 = 92% with bge-m3, 20/25 = 80% with embeddinggemma
```

Every passage carries the file and the page it was lifted from, so an answer
built on one can be checked against the document rather than believed.

### What the questions are not

The fifteen cases deliberately avoid the wording in the index. They ask for
*λεφτά* where the document says *εκτιμώμενη αξία*, for how long a project
*κρατάει* where it says *διάρκεια*, and when someone *παίρνει τα χρήματά του*
where it says *τρόπος πληρωμής*. A case that reuses the indexed phrasing
measures string matching and reports it as meaning.

### Where embeddinggemma fails, and why that is the interesting part

The one outright miss is the greeklish question, which is what the lecture
predicts. The scores say more than the miss does: for `ti eggyitiki zitaei o
Dimos Aliartou` the top three score 0.23, 0.21 and 0.20 — flat, and low. The
model has no signal and is close to picking at random. The same question in
Greek scores 0.46, 0.44, 0.43: twice as high, and still flat.

Which is the second finding, and the one worth keeping. **In Greek it also
fails.** The question names a municipality and a topic; the index holds a
passage with both. What comes back instead is the right municipality with the
wrong topic, then the right topic with the wrong municipality. A vector is one
average of meaning, so it cannot hold two conditions at once and insist on
both. Three of the four hit@1 misses are this same shape.

English, by contrast, works perfectly: *What quality certifications does the
Aspropyrgos tender require?* returns the Greek passage first. Crossing
languages is easy for this model; crossing scripts is not.

### A second model, and what it says about the test set

The optional exercise is to try another embedding model. It was not a small
difference.

| | hit@1 | hit@3 | dimensions | time |
|---|---|---|---|---|
| embeddinggemma | 11/15 = 73% | 14/15 = 93% | 768 | 35s |
| bge-m3 | **15/15 = 100%** | **15/15 = 100%** | 1024 | 69s |

bge-m3 fixes precisely the four cases diagnosed above: the three that wanted a
municipality and a topic at once, and the greeklish one. On the greeklish
question the two models look like this:

```
embeddinggemma   0.228  0.213  0.202    gap 0.015, three unrelated passages
bge-m3           0.373  0.343  0.311    gap 0.030, the right one first
```

The second and third places are the tell. bge-m3 returns the right passage,
then the same municipality on a different topic, then the same topic at a
different municipality — it has understood both halves of the question from
Latin letters. embeddinggemma returns three passages related to neither, at
scores so close together that it is choosing almost at random.

The honest reading of 15/15 is not that bge-m3 is perfect. It is that **these
fifteen cases no longer tell the two models apart**, and a test set that
everything passes has stopped being a measurement. The next set needs
questions that are harder than these: two notices that share a template and
differ in one clause, a question whose answer is split across two passages,
a figure that appears twice in a document with and without VAT.

Two days ago an evaluation here sat at 141/141 while a defect hid behind it.
A perfect score is a reason to write harder cases, not to stop.

So `EMBED_MODEL` now defaults to bge-m3, measured rather than assumed, and
`--model` still runs the course's:

```bash
python eval_search.py --model ollama/embeddinggemma
```

### Ten harder cases, and what they exposed

Fifteen cases that everything passes is not a measurement, so ten were written
to fail: a standard identified by what it is for rather than its number, two
passages differing in a single token, a figure that appears with and without
VAT, a question asked from the bidder's side, a negation, and the greeklish
and cross-language cases stacked on top of the others.

| | easy hit@1 | hard hit@1 | hard hit@3 | all hit@3 |
|---|---|---|---|---|
| embeddinggemma | 11/15 = 73% | 5/10 = 50% | 6/10 = 60% | 20/25 = 80% |
| bge-m3 | **15/15 = 100%** | 5/10 = 50% | **8/10 = 80%** | **23/25 = 92%** |

The row that matters is the third column of the first two: **on the hard cases
the two models tie at 5/10.** Everything that separated them lives in the easy
set. bge-m3's remaining advantage is hit@3 — it keeps the right passage within
reach where the other loses it entirely — which is the number RAG actually
needs, but it is a narrower claim than 15/15 against 11/15 suggested.

What both fail at is the same thing, and it is not Greek:

- *Which tender wants certification for handling personal data?* → neither
  finds it. The passage says ISO 27701 and nothing more. The question never
  says 27701, and an embedding model does not know that 27701 is the privacy
  standard. Same for ISO 20000 and IT service management.
- *Which municipality wants ISO 27001 in the 2022 edition?* → bge-m3 puts it
  third, embeddinggemma misses. Two passages here differ in exactly one token,
  `27001:2022` against `27001:2013`, and a version number barely moves a vector
  built from 800 characters of boilerplate.

That is a knowledge gap, not a language gap, and no embedding model closes it.
What closes it is a keyword filter beside the vector search, or a glossary that
expands "personal data" to 27701 before the query is embedded. Worth knowing
before reaching for a bigger model.

Three of the hard cases passed where they were expected to fail. The two
identical template passages are told apart correctly, because the municipality
in the stored question does the work the identical text cannot. The negation
case lands first. And the contradiction case — the tender that writes «το ένα
τοις εκατό (2%)», one percent in words and two in digits — comes back first,
which is a defect in a published Greek tender that the index now has on record.

### What hit@k does not measure

An audit of the 54 passages against their own topics flagged five whose answer
seemed not to discuss the topic its question asks about. Two of the five were
the audit's own fault: «Τεχνική και επαγγελματική ικανότητα» is a selection
criterion, and the word list checking that category simply lacked the word
ικανότητα. Three were real, and a stricter check found a fourth:

| | was | is |
|---|---|---|
| TR34 | a rule about consortia, filed under certifications | the six standards the hospital actually requires |
| TR35 | third-party capacity, filed under contract terms | the contract's duration, and its question rewritten to ask for it |
| TR46 | ESPA capacity and then contact details | the ISO 9001 clause from the other PDF of that notice |
| TR10 | cut mid-word, starting «στοποιητικών» | the clause listing ISO 9001, 45001 and 27001 |

Each kept its id, so the 25 cases that name them stay valid. **Not one number
moved.** Both models score exactly what they scored before: 23/25 and 20/25 at
hit@3. The index previously held four passages that could not answer the
question they were filed against, and the metric never noticed — because
**hit@k measures whether the right passage was found, not whether it holds the
answer.** Repairing them improved the search and earned no credit, which is the
clearest statement of what the number is blind to.

Two of the repairs also put standards into the index that were not in it
before: ISO 45001 for workplace safety and ISO 37001 for anti-bribery appeared
nowhere across 54 passages until TR10 and TR34 were re-cut.

`search/check_faq.py` is the check that would have caught all four. It asserts
that every answer uses its topic's vocabulary, is long enough to be a clause,
and starts where a clause or list item starts. Run it before building the index.

### The template problem

Two passages in the index are character-for-character identical and come from
different municipalities — Aspropyrgos and Makrakomi, pages 22 and 21 of their
respective tenders. Two more are 99% identical. Greek tender documents are
built from the same official template, so the certification clause is copied
verbatim between them.

The text alone therefore cannot say which tender it belongs to. Only the
metadata can, which is the argument for carrying the notice, file and page on
every passage rather than storing the text by itself.

### Running it

```bash
ollama pull embeddinggemma
cd search
python build_index.py     # 54 passages, 768 dimensions, 37s, 0.5 MB
python eval_search.py
python search.py "χρειάζομαι ISO για τον Ασπρόπυργο"
```

The index is a JSON file, not Chroma. Slide 28 of the lecture offers a list in
memory for a few hundred items and 54 is that; chromadb would pull onnxruntime
into an image that serves an API and nothing else. It is keyed by id rather
than by position, so a passage inserted into the middle of `faq.json` cannot
silently shift every answer.

## Reading the documents

The search above works over 54 hand-curated passages. This reads the documents
themselves — 64 PDFs, 2,815 pages, 18 notices — and is the «μία φορά» flow the
lecture describes: documents in, vectors stored, and answering never opens a
PDF again.

```bash
python search/ingest.py --estimate        # 12,123 chunks, no embedding
python search/ingest.py                   # all of it, resumable
python search/ingest.py 628490-2026       # one notice
python search/search_docs.py "τι εγγυητική ζητάει;" --buyer ΛΕΒΑΔΕΩΝ
```

### Five decisions, each measured rather than assumed

**Format.** PDF only. The corpus holds 64 PDFs and not one Word file, because
Greek contracting authorities publish PDF, so there is no `read_docx` here.
1.8% of pages carry almost no text and are probably scans.

**Cleaning.** 265 hyphenated line breaks (`αποκλει-\nστικά`), 21 header lines
repeated on every page, and tables of contents whose leader dots make them look
like clauses. All three are removed. Two things the lecture warns about turned
out not to apply: a scan of 413,564 characters found **zero** decomposed
accents, so NFC normalisation has nothing to do here, and the page-number
pattern needed widening — Greek tenders write «Σελίδα 6» as often as the
lecture's «Σελίδα 6 από 8».

**Chunk size: 800, overlap 250.** The size is the lecture's. The overlap is not,
and the reason is a measurement: a clause here runs to a median of 385
characters, but **30% of them pass 1,500**. Those long ones — selection
criteria, technical specifications, exactly what a screening needs — are split
whatever size is chosen, so the overlap is what keeps the halves joined. 250 is
the smallest that carries two full sentences of Greek legal prose.

| size / overlap | chunks | mean length | hours to embed |
|---|---|---|---|
| **800 / 250** | **12,123** | **648** | **2.6** |
| 1200 / 300 | 8,144 | 944 | 1.8 |
| 1500 / 400 | 6,692 | 1,169 | 1.4 |
| 2000 / 400 | 5,060 | 1,471 | 1.1 |

The estimate was 5.5 hours at bge-m3's measured rate. The run took **26.2**,
and the gap is worth recording because it was not the corpus. Sixteen of the
seventeen notices embedded at 0.57 to 0.75 chunks a second, exactly as
measured, and together they took **4.9 hours**. One notice, 630704-2026, took
**21.3 hours for 532 chunks** — a hundredth of that rate. Its chunks are
ordinary: median 670 characters against 673 for the rest, longest 1,536
against 2,932. Nothing in the text explains it, so the cause was the machine
rather than the data, which is the kind of thing an estimate cannot cover and
a resumable run can survive.

**Metadata: notice, file, page, buyer, CPV.** The first three are the citation.
The last two are filters, and they are not decoration: two passages in this
corpus are identical character for character and belong to different
municipalities, because Greek tenders are built from one official template. No
amount of similarity can tell them apart — `--buyer` can.

The buyer is resolved properly rather than guessed. A TED notice lists several
organisations and a contact person; `ContractingParty` points at an id such as
`ORG-0001` and the `Organizations` section maps it to a name. Only
`Company > PartyName > Name` is read, so the contact person — a private
individual — never enters the index. All 18 notices resolve.

**Updating: by notice, not by file.** The lecture deletes a document's old
chunks by file name before re-adding it. A Greek tender is amended by
publishing a *further* document, and this corpus already holds one «Αίτημα
διευκρινίσεων», so the unit that goes stale is the notice.

That clarification earns its place. Asked what certifications 641905-2026
requires, the top passage is the authority answering a bidder: the tender says
ISO 27001:**2022** in one article and 27001:**2013** in another, the 2013
edition **was withdrawn and its certificates ceased to be valid on 31/10/2025**,
and the 2013 reference is confirmed as an error. A system that indexed only the
original tender would state a requirement that had been corrected in public.

### No Chroma, and this time not by choice

`build_index.py` argued against chromadb for 54 passages. At 12,123 the
argument would have gone the other way — except chromadb requires onnxruntime,
which publishes no wheel for this project's Python and therefore does not
install at all. The same dependency weight, in a harder form.

`store.py` does what Chroma would for a corpus this size: one array, one dot
product against all of it. Vectors are normalised on the way in, so the dot
product *is* the cosine. At 12,000 × 1,024 that is 12M multiply-adds, which
numpy does in milliseconds. What is given up is concurrent writers and a corpus
larger than memory; at 50 MB and one writer, neither is true yet.

The same trap caught pymupdf: version 2.x pulls `pymupdf4llm`, which pulls
onnxruntime in turn, so the dependency is held below 2.0.

## Layout

```
core/config.py     every setting, declared once and validated at startup
services/ted.py    the notice reader: the facts, and the refusal to guess
services/screen.py the prompt in five parts, the retry, the orchestration
services/llm.py    the model call, with what it cost
schemas/screen.py  the closed sets the model cannot answer outside of
routers/screen.py  POST /screen, GET /notices
run_eval.py        the score over the golden set
search/            the FAQ search (passages, cases, index, hit@k) and the
                   document pipeline: documents.py, ingest.py, store.py
judge.py           the expensive check, for the one thing rules cannot grade
tests/             the parser, the schema and the golden set as a file
Dockerfile         the image: dependencies, then code, then the notices
docker-compose.yml one service, the key from .env, port 8000
```

## How to run

```bash
uv sync --group dev
cp .env.example .env          # then fill in your API key
uv run fastapi dev main.py
```

Or in a container, which needs no Python on the machine at all:

```bash
cp .env.example .env          # then fill in your API key
docker compose up -d --build
curl http://localhost:8000/api/v1/health
```

The image carries the 39 XML notices and the evaluation, but not the 94 MB of
tender documents under `corpus/documents/`: no current code path reads them,
they are gitignored, and leaving them out makes the image about sixty times
smaller for identical behaviour. When indexing lands they come in here or
arrive as a mounted volume.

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

Inside the container the same commands work with `docker compose exec api`
in front, which is the point of shipping the evaluation with the image:

```bash
docker compose exec api python run_eval.py --repeat 3
```

And the judge, which is read rather than averaged:

```bash
uv run python judge.py --limit 3
uv run python judge.py --model ollama_chat/gemma3:4b --limit 3   # another family
```

## What it costs

A 100-page document never goes into the prompt whole; only the 6-8 most relevant
chunks do. Targets: under 2 cents per notice screened, under 1 EUR to index all
40. Evaluation repeats (`--repeat 5`) run against a local model through Ollama so
they cost nothing.

The provider key lives in `.env`, which is ignored and never leaves the machine.
