# Changelog

## 0.6.0 (Python) and TypeScript 0.2.0

Both packages ship the same checks and give the same results. New since 0.5.0 and TypeScript 0.1.0: structured extractions checked field by field (with `rows`, `near`, `omissions`, `consistency`, and labels held by default), `extractive`, `quotes` and `cited` for text answers, `r.attribution()`, `r.utilization()` and `blame()`, credentials held to their issuer (`on_secret`), shell egress (`on_shell`), and OpenTelemetry in and out. Every change below was measured by the improvement loop (`docs/loop/`), most on data held out and read once.

### Answers: which chunks an answer used, and whether a fault is retrieval's or generation's

- `r.utilization()` (Python and TypeScript) gives each source, the question aside, the answer values it holds on its own (`ground` against that source alone: every chunk that holds a value, where `citations()` names one), the largest share of one answer sentence's content words it holds (`words`), and its sentences that hold a value or an answer word, ranked by values, then words. Positions count code points. It is a report, computed on request; `ground`'s checks and every default report are unchanged.
- `blame(question, chunks, answer, reference=None)` says whether a wrong answer is retrieval's fault or generation's, from values. `retrieval`: a reference value no chunk or the question holds (`reference_unretrieved`, and `retrieval_recall`). `generation`: an answer value no chunk holds (`answer_unsourced`), a reference value the chunks hold that the answer does not state (`reference_omitted`), or an answer number that misstates a reference figure a chunk writes (`answer_misstated`: near it, as precise, and written in no chunk). The answer states a reference value only when it writes the same value (numbers by value however written, dates by day, times by minute, other values by letters and digits), not within `ground`'s rounding tolerance: one digit off is a generation error. Without a reference the verdict is `generation` or `unknown`, never `ok`. Options go to `ground` (`percentages=True`, a `policy`).
- RAGBench validation, all twelve domains (10,292 answers; `benchmarks/utilization_suite.py`): document sentences ranked by `words` put the ones TRACe calls utilized first at an AUROC of 88.77 (round 25's target 88.0); by the values they hold, 73.27 on the 56.7% of answers that state a value (target 72.0).
- Synthetic blame cases from 4,067 adherent answers (the review's, section 3.4), agreement: reference itself 93.31, the value one digit off at every mention 92.77, the same over the chunks left when the value's holders are dropped 89.37, the reference over those chunks 89.37 (target 85 each). The review's prototype changed only the first mention: 1,749 of the answers write the value twice, so one right copy is left, and blame says generation for 81.49 of those cases.
- Against a real reference: RAGBench's FinQA and TAT-QA validation rows join FinQA's and TAT-QA's dev gold answers by question text (5,098 of 5,102; 4 ambiguous dropped). Agreement with TRACe's verdict is low, and reported, not a bar: 20.28% (a verdict on 46.49% of rows, 43.63% of those agreeing), and 30.54% with `percentages=True` (75.66% decided). TRACe's labels say whether an answer is supported by its chunks, not whether it is right; FinQA's gold answers are computed (a sum or mean no chunk writes reads as `retrieval`) or rounded differently from the answers ("57%" against "57.03%" reads as `generation`). Without a reference, against TRACe on all twelve domains: `generation` on 450 answers, 20.67% of them labelled unsupported, as the review found.

### Answers: citation markers checked against the sources they name, on request

- `ground(..., cited=True)` (`{ cited: true }`) reads a text answer's citation markers (`figured/cite.py`, `js/src/cite.ts`): `[1]`, `[1, 3]`, `[2-4]`, `[Doc 2]`, `[Source 2]`, `[Passage 2]`, `[Ref 2]`, `(Source 2)` and `[^2]`, one to three digits, 1-based. A marker at the head of a sentence, with only markers and punctuation before it ("… in 1889. [2] It …"), cites for the sentence before. The markers are blanked with spaces before the values are read, so every position in the report still points into the answer. `attribution()` gives each sentence its `start`, `end`, `text` (markers out), the labels it `cites`, each value it states with every source that holds it alone, the closest source sentence, and a verdict. A sentence that cites is `supported` when each of its values stands in a cited source, each quotation in it stands in one, and the cited sources hold at least 40% of its content words. It is `misattributed` (`instead` names the source) when another source holds all its values and quotations and 30% more of its words, or when the cited sources lack a value or a quotation that source holds; `unsourced` when no source holds a value or quotation, or all of them together hold under 40% of its words; `weak` when the sources together hold it and none does alone (not flagged); `dangling` when it cites a source that is not there. Each misattributed, unsourced or dangling sentence is a finding, which names the source that holds it. These are findings, not checks: `ok` is unchanged. A sentence with no marker is `uncited`. Off by default, so markers are read as they were before and every default report is byte-identical. It takes about three times as long as `ground` without it, since each source is read alone.
- **HAGRID dev** (`benchmarks/attribution_suite.py`; each sentence that cites, its markers before its closing punctuation, against all of its query's passages): with its citation swapped to another passage, 79.75% caught (1,457 cases); a sentence whose quotations all stand in a passage, cited to one that holds none of them, 100.0% (100). Sentences HAGRID's annotators judged attributable are flagged 5.10% of the time (431), those judged not attributable 33.68% (95). On the review's train-only loader: 79.76%, 100.0%, 5.22%. Deciding a sentence that states values on its values alone (the scout's split) caught fewer swaps for as many flags: 72.13% at 5.34% with a 50% bar and no relative rule, 77.08% at 4.87% with this one's 40% and 30%; the relative rule (flag a held sentence when another source holds 30% more of its words) adds about 6 points of swaps for 0.5 of flags.

### Answers: quotations checked word for word, on request

- `ground(..., quotes=True)` (`{ quotes: true }`) checks each quotation of a text answer: text between `"…"` or `“…”` on one line, up to 600 characters, holding a letter or a digit (`figured/quotes.py`, `js/src/quotes.ts`). It must stand in a source, or else the question, with case, white space and punctuation aside: both sides are ASCII-lowercased and every character but ASCII letters and digits is dropped. Across an ellipsis (`...`, `…`) or an editor's bracket (`[…]`, `[the court]`), its parts must stand in one source in order. Each quotation is a `quote` check. One a source holds is sourced there, and `citations()` quotes its span. One none holds is unsourced, how `verbatim` ("no source writes this quotation; the closest, in source2: …"), with a `misquoted` finding. Before, a quotation was read only for its values, so a made-up or altered quote of words passed. Off by default: every default report is byte-identical.
- **HAGRID dev** (`benchmarks/attribution_suite.py`; GPT-3.5 answers over Wikipedia passages, the queries RAGBench also holds left out): a gold quotation with one word replaced by a word no source holds, 100.0% caught (361 cases); one replaced by as many words of another query's passage, three words or more, 99.32% (148). HAGRID's own gold quotations are flagged 14.6% of the time, nearly all reference titles GPT-3.5 made up ("How Capacitors Work."); none that a passage writes is flagged.
- **False alarms**, good answers holding a quotation flagged (by each set's own label): HaluBench dev 2.56% (2 of 78), with 97.4% of its flags on hallucinated answers; RAGTruth train 7.93% (66.2% of flags on hallucinated answers); RAGBench validation, ten general domains, 5.18%; FinQA and TAT-QA 4.26%. Most are titles a model names from memory ("The Sopranos") and questions it restates in quotation marks, which no passage writes, so it stays opt-in.

### Answers: a total, tax or line amount that breaks a relation the document's own numbers keep, on request

- `ground(extraction, sources, consistency=True)` (`{ consistency: true }` in TypeScript; the rules are in `figured.relations`) reads the relations an extraction's field names imply: `items_sum` (a top-level list's line amounts sum to the subtotal, or the total, less or plus its tax, service and discount), `charges` (subtotal + tax + service - discount = total), `line` (quantity × unit price = line amount) and `percent` (a list's percentages sum to 100). A relation that fails is flagged only when the document vouches for it: one of its fields, changed to a number the document prints after that field's label or on its record's row, makes it hold to a cent (or 0.05%). That field gets a `relation` check with status `inconsistent` (`how` the rule), an explanation naming the document's number ("menu[1].price is 18,000, but the document prints 42,500 for it, and with 42,500 the 3 price values of menu sum to subtotal_price"), and an `inconsistent` finding; `ok` is false. A number read with its thousands separator the other way ("6.000" as 6) is no repair. A string in parentheses ("(12,700)", or "12,700)" with its first one lost) is a negative amount. A relation that fails but that the document does not vouch for, and a start date after its end, are `relation_note` findings at the new severity "info", which never touch `ok`. Off by default; every default report is byte-identical.
- CORD v2 receipts, dev half, each number of the gold replaced by another number the same receipt writes (`benchmarks/fields_suite.py consist`; every value check passes it): caught 15.59% to 36.58% (round 24's target 28), correct receipts flagged 0 of 512 (limit 0.6%). FATURA's invoices, dev half: 0 of 4,200 correct invoices flagged, though one in seven prints totals that do not add up. VRDU, ExtractBench short and ExtractBench medium and long dev: 0 correct documents flagged (limit 0.1%).

### Answers: a value printed after another field's label is unsourced

- A field outside any list is held to its label, by default, in Python and TypeScript. When the document prints the field's own label once with another value on its line (found as `omissions=True` finds it), and its value stands on the label line of another field of the same answer, each of its checks is unsourced, how `misbound`, shown as `contradicted`, and the explanation names both labels ("the document writes 434.42 after \"SUB_TOTAL\", not after \"TOTAL\""). A field whose own line also writes the value, or whose label the document does not print once with a value, is not held. It reuses the omissions label matcher (`figured/labels.py`, `labels.ts`).
- **Dev halves** (`benchmarks/fields_suite.py consist`, default options): FATURA invoices' sub_total/total and date/due_date swaps 1.33% to 68.44% caught (round 24's target 65), CORD receipts' subtotal/total swaps 0% to 51.40% (target 50); one number replaced by another the document writes, 6.16% to 15.91% on FATURA and 15.59% to 17.35% on CORD. `fatura_suite.py`'s own swaps 0.66% to 67.30%, digit corruptions 99.88% to 99.89%. Correct fields flagged are unchanged to two decimals on CORD, VRDU, CUAD, FATURA and ExtractBench short and long, and no gold document is flagged. Of about 227,000 dev reports hashed before and after, only extractions where a field holds another field's labelled value changed; every text answer (RAGTruth, RAGBench, HaluBench, SummEdits, MultiHiertt) is byte-identical.

### Answers: a field left empty while the document labels a value, on request

- `ground(extraction, sources, omissions=True)` (`{ omissions: true }` in TypeScript) flags a null or blank field of a structured answer when a source plainly writes a value for it. Outside any list (rule `label`), the field's name, split from snake_case or camelCase, with a trailing type word ("price", "amount", "number", "date", ...) dropped while another word stays, must be the whole label of exactly one line, at its start (after a section number such as "10.3" or "(e)") or after white space and followed by ":", and be followed on that line by a value of the field's type: an amount, a number, a date or text, by the name. "Invoice Date: ... Due Date : ..." is `due_date`'s line, not `date`'s; a placeholder ("—", "N/A") is no value, and a bare "Agency:" followed by another label is a blank form. In a list of records (rule `sibling`), at least 3 of the 12 records around it hold a number in the field, 2/3 of those with a row write it on their row, and its own row writes a number of 10 or more none of its fields holds.
- Each such field is a check of kind `field`, status `omitted` (how `label` or `sibling`), with an `omitted` finding ("the document writes \"TOTAL 31,500\" but total is empty"). `citations()` quotes the line, `annotated()` puts the field on its line ("total: null [omitted: TOTAL 31,500]"), `explain()` gives the reason, and `ok` is false. Off by default: every default report is byte-identical.
- **Dev halves** (`benchmarks/fields_suite.py omit`, each gold field nulled in turn): FATURA invoices 0% to 30.56% caught (round 24's target 30), CORD receipts 0% to 23.94% of top-level fields (target 23) and 15.51% of all. **False alarms** per 1,000 of the gold's nulls, each document filled out to its schema: FATURA 0.10 (limit 0.15), CORD 0.51 (0.6), CUAD 0.13 (0.2), VRDU 0 and ExtractBench short 0 (0.05), medium and long 0.06 (0.1). The six on CORD are totals and sub-totals the receipt prints and the gold leaves out.

### Numbers: "mln" and "bln" are scale words

- "5 mln" and "2.3 bln" are read as 5,000,000 and 2,300,000,000, as "5 mn" and "2.3 bn" already were, in Python and TypeScript. Before, a summary that wrote "5 million dollars" of a chat's "5 mln bucks" was flagged as unsourced.
- SummEdits dev (`benchmarks/summedits_suite.py`; summaries of 113 documents in 10 domains, labelled consistent or not): faithful summaries flagged 4.17% to 2.86% (samsum chats 19.88% to 9.94%), balanced accuracy 51.19 to 51.51. Every other dev report is byte-identical, about 165,000 of them.

### Answers: a string field with no content word is checked as written

- A string field of an extraction with letters but no content word (no word of three letters or more that is not a stopword: a program's time slot "Su 4p-5p", a quarter "Q4", "WHO"), and that no other check reached, had no check at all. Now it must be a span of a source, flattened (lowered, every run of spaces and punctuation but `. - % $ _` made one space). Two kinds of value pass without it: one made only of initials ("N M", "L.U.R."), which forms split and join at will, and one written twice ("530a-6a 530a-6a") when either half is a span. Otherwise it is an unsourced `sentence` check, how `as_written` ("no source writes this value, punctuation and spacing aside"), and an `unsourced` finding. Text answers never reach it.
- CORD v2 receipts, dev half, each string field given the same field's value from another receipt: strings 95.15% to 97.64% caught (round 22's target 97.0), all corruptions 90.58% to 91.65%, correct fields flagged unchanged at 0.53%. VRDU's forms, dev half: corruptions caught 94.93% to 95.43%, correct fields flagged 1.42% to 1.43% (two program names an OCR layer split, "Sa 6a A7N More in the A M"). CUAD dev: 92.60% to 92.61% caught, flagged unchanged at 0.07%. ExtractBench short dev: 66.41% to 67.60% caught, correct fields flagged 3.58% (one more field, a unit "in3"), `computed_or_inferred` flagged 1.65% to 1.66%; medium and long: 39.93% to 39.99% caught, correct fields flagged unchanged at 0.19% (no field more). Without the two exemptions VRDU's correct fields flagged were 1.49% (seven "N M" written nowhere in their form, eight program names written twice). Most of CORD's gain is in counts ("x1" given as "2X"), so a rule for values with no digit would miss it; matching with every space and punctuation mark taken out (`1X` against "1 X") leaves CORD at 96.99% and ExtractBench short strings 2.4 points lower.

### Answers: a field read as several sentences is checked

- A string field that the sentence splitter reads as two sentences or more got no check at all. That covers a name with initials ("JAMES W. NANTZ III"), one with abbreviations ("Glu Mobile, Inc. f/k/a Sorrent, Inc.", "Co. LTD.") and a clause of two sentences. The word check took only a one-sentence value. Such a field, not a span of a source, is now an unsourced `sentence` check and an `unsupported_words` finding when a word of it stands in no source ("no source holds \"nantz\""). Words standing in different sentences of the source are not flagged.
- With `extractive=True`, a text answer whose every break follows an initial or an abbreviation ("Inc.", "Co.", "f/k/a", "Jr.") is one sentence. Each of its parts is checked as a one-sentence answer is. A paragraph of real sentences is left to `support()`, as before. Default text answers are unchanged.
- **CUAD v1 contracts, dev half**, each field given the same field's value from another contract: caught 92.60% to 97.76%, correct fields flagged unchanged at 0.07% (a substring check: 100% caught at 21.03% flagged).
- **Other extraction sets, caught:**
  - VRDU dev: 94.93% to 96.14%;
  - CORD dev: 90.58% to 90.59%;
  - ExtractBench short: 66.41% to 66.68%;
  - ExtractBench medium and long: 39.93% to 40.10%.
  - Correct fields flagged are unchanged on every set.
- **HaluBench dev with `extractive=True`:** HaluEval balanced accuracy 92.84 to 94.19, CovidQA 76.4 to 76.6.
- **Reports:** every default text answer's report is byte-identical (117,265 RAGTruth, RAGBench, HaluBench and MultiHiertt reports). With the rule switched off, every report matches round 21's.

### Answers: a receipt line's row found by its name, under `rows=True`

- With `rows=True`, a record with at most one located value (a receipt's line: a name, a count under 100, one price) has its row where its names stand: its string fields with no digit, of four characters or more, each written on exactly one line of the source (not inside a longer word), all on the same line. Before, a row needed three located values, so a receipt had none and its rows went unchecked. Records with two or more located values keep their rule. A record placed by its names is not flagged for a value ten records of the list or more hold in that field: on a bankruptcy creditor list every creditor holds its page number, and an address number ("Suite 100") on one creditor's row made 45 others' pages (100, 101, 111) look read from it. Off by default; every default report unchanged (per-leaf outcomes identical on CORD, VRDU and ExtractBench short, medium and long dev).
- CORD v2 receipts, dev half, each record's price given the next record's: 0.74% to 41.14% caught (round 21's target 40), correct numbers flagged unchanged at 0.00% and correct fields at 0.53%. ExtractBench medium and long dev with rows: row misreads caught 49.15% to 49.21%, correct numbers flagged 0.30% to 0.31% (round 19's ceiling 0.45); with `near` too, correct fields flagged 0.48%, as before (round 20's target 0.5). VRDU forms dev with rows: correct numbers flagged 0.00%, as without. The anchor is kept to records with at most one located value: used for records with two as well, it catches 50.55% on CORD but flags 0.65% of the filings' correct numbers.

### Answers: a number held in a string field is checked as written

- A string field of an extraction that holds digits and at most three letters, and that no other check reached, is a number the schema types as a string: a receipt's "25.000" (Indonesian twenty-five thousand), "Rp 25.000", a quantity "x2", a date cut short as "04/06/". Before, it got no check at all: the text check leaves numbers up to 100 alone, and reads "25.000" as 25. Now its run of digits must be written as such in a source; two or more runs must stand in one source in order, each pair apart by one to three characters that are neither letter nor digit. A field that is a span of a source with its separators changed ("13342B105" written "13342B 105") passes as before. Otherwise it is an unsourced `number` check, how `as_written`, naming the digits no source writes ("no source writes \"31.500\"", or "\"04\", \"06\" together, in that order"), and an `unsourced` finding. Text answers are unchanged.
- CORD v2 receipts, dev half, each string field given the same field's value from another receipt: 66.37% to 95.15% caught, all corruptions 78.14% to 90.58% (a substring check: 82.67%), correct fields flagged unchanged at 0.53%. VRDU's ad-buy and registration forms, dev half: corruptions caught 87.14% to 94.93% (substring: 98.30%), strings 85.72% to 94.79%, correct fields flagged unchanged at 1.42% (substring: 5.66%). ExtractBench short dev: 65.37% to 66.41% caught, correct fields flagged 3.50% to 3.58%; medium and long: 39.88% to 39.93%, flagged unchanged at 0.19%. Of 146,183 dev reports, 128 extractions change and every text answer's report is byte-identical.

### Answers: a string field's words near each other, on request

- `ground(extraction, sources, near=True)` (`{ near: true }` in TypeScript): a string field that is not a span of a source passes only when its words, its checked numbers and dates aside, stand near each other in one source, each within W characters of one place its rarest word is written (W = 200, or three times the words' length if longer). Without it a string passes when its words stand in one source "sentence", and a table in a PDF text layer has no full stops, so one sentence can hold thousands of words. One that is not near is a `sentence` check, unsourced, and an `unsupported_words` finding ("its words stand in the sources, but never near each other"). Off by default; text answers and every default report unchanged.
- With `rows=True` as well, a record's string field that `near` flags passes when every word of it, its checked values aside, stands on its record's row, the line either side of it, or the nearest line above the row that holds no digit and some letter (the group's heading: a bond's issuer). Only the nearest heading counts: reaching two up let a name taken from the issuer before pass.
- ExtractBench medium and long dev, each string field given the same field's value from another document: 29.71% to 48.70% caught (round 20's target 45), all corruptions 39.88% to 42.71% (a substring check: 43.57%), correct fields flagged 0.19% to 1.05%. With rows on too, correct fields flagged 1.13% to 0.48% (round 20's target 0.5), strings caught unchanged. Each record's first string given another document's value, the rest of the record kept so it keeps its row: 44.36% caught with or without the heading rule. Short dev: strings 77.25% to 79.56%, correct fields 3.50% to 3.51%. CORD v2 receipts, dev half: strings 66.37% to 71.36%, correct fields flagged unchanged at 0.53%.

### Reports: citations of a large extraction in under a second, in TypeScript

- `citations()` and `annotated()` lowercased the whole source once per field quoted (and in TypeScript also split it into code points). On a 579,000-character filing with 47,930 fields that took 208 s in TypeScript and, by estimate, about 24 minutes in Python; the source is now read once per report: 0.65 s and 2.3 s. Quotes unchanged.

### Answers: values read from the wrong row, on request

- `ground(extraction, sources, rows=True)` (`{ rows: true }` in TypeScript) checks a list of records against the rows of the sources. A record's row is the one line most of its located values share: numbers, and strings of six characters or more holding a digit (an ID, a date), three located at least, with no tie. A number written outside its record's block (its row and the lines after it, up to the next record's row) and on another record's row, whose same field holds that value, is `contradicted`; the explanation names the record it belongs to ("on the row of checks[2], whose amount it is, not on checks[1]'s row") and the citation quotes that row. Whole numbers under 100 neither vote nor are flagged. Off by default; text answers and every default report unchanged.
- ExtractBench medium and long dev, each record's number given the next record's value (a value from the next row, which the document writes, so a substring check and every value-only check pass it): 0.00% to 49.15% caught (round 19's target 40.0), correct numbers flagged 0.03% to 0.30%. Short dev: 1.26% to 66.21%, correct numbers flagged 4.00% to 4.03%. Field names do not work as a signal there: in these documents' tables a value's label is a column header far from it, and correct and moved values stand near their field's words about equally often (46% against 55%).

### Answers: digits written with a leading zero

- A number in an answer's text written with a leading zero ("001091", "NJ 07070", a CUSIP "020002101", an account "0123456789") is sourced when a source holds the same digits as a whole token. Before, it was read as 1,091 or 7,070, which no source holds as a number (a bare run of five digits or more is an identifier there), and the fallback searched the digits without their zeros, so it was never found however the source wrote it. Tool arguments keep their own rules; this reaches only text: answers to `ground`, fields of an extraction, and an agent's own messages.
- ExtractBench medium and long dev, whole extractions: correct fields flagged 2.21% to 0.19% (round 19's target 0.50; a substring check flags 3.45%), corruptions caught 39.89% to 39.88%. Short dev: correct fields flagged 3.94% to 3.50%, corruptions caught unchanged. Of 146,183 dev reports, the rest change in one: a RAGBench answer quoting the SQL state "08003" its source holds. In agent runs, 76 values in the agent's own messages that had been warned about are now sourced (AgentDojo and AgentDyn's "0123456789", a ZIP code 02115); no call's decision moves. `ground`'s time is unchanged within 1%, and `before_call`'s.

### Answers: long extractions read their document once

- A structured extraction reads each long source (over 2,000 characters) once per call, not once per field. Its sentence index, its flattened text and its tables are kept for the last 64 long sources, in Python and TypeScript, so a batch of answers about one document reads it once too. The numbers and dates a monitor reads are read once per call while an extraction rebuilds its monitor. Every report is byte-identical: 146,183 dev reports across RAGTruth, RAGBench, the ten domains, HaluBench, MultiHiertt and ExtractBench, `support()` rows included.
- ExtractBench's three largest medium and long dev extractions (35,239, 47,930 and 50,672 fields) take 19.4 s together, against 222.3 s before (round 19's target 45). `ground` on text answers is unchanged within 1% on RAGTruth, RAGBench, the ten domains, HaluBench and MultiHiertt (interleaved, with every cache emptied before each call), and `before_call` within 0.5%.
### Answers: structured extractions

- `ground` takes a structured answer, a dict or list as JSON gives it (an object or array in TypeScript), and checks each field against the sources. A number must be one a source writes, sign aside, to 1e-9 relative ("$22,027.00" and "(22,027)" hold 22027; a figure with a scale word also holds its digits as written, 412 for "$412 million"); counts are not exempt. A string is checked as an answer is, with the extractive rule on when it has words beyond the values it states ("March 14, 2024" is one date, checked as a date). Nulls, booleans and blank strings are skipped. Citations, `to_dict()` values and `explain()` carry each field's `path` ("lines[0].amount") in place of a position; `annotated()` gives one line per field with its marks. A text answer's report is unchanged.
- ExtractBench (short documents with a text layer; revision 1a4a8f34, Apache-2.0; dev half): corruptions caught 31.80% to 65.37% (round 18's target 60.0), against 31.80% checking "field: value" as text; numbers 29.18% to 58.01% (a substring check: 53.81%); correct fields flagged 3.61% to 3.94%. One call per extraction: 7.0 ms at the median, 13.6 times faster than a call per field. Every default text report byte-identical; `ground` on text within 1.3% of before in Python, unchanged in TypeScript.
- `extractive=True` tests whether the answer is a span of a source before scoring its words, when the sources' flattened text is at hand; the result is the same.

### Answers: sentences that compare

- In a sentence that compares ("compared", "from", "than", "versus", "vs", "prior", "previous", "preceding", "over"), a year standing across the comparing word from a number is the other side's year, not the number's: "$340 in the fourth quarter, up from $315 in 2022" no longer marks $340 as 2022's. A cue still ties them: a colon before the number, the year in parentheses or after "in" just after it, or "respectively". "from" counts only when a figure or, within 25 characters, a year follows it ("from the year ended 2016"), not in "income from operations". A word that opens an amount ("less than $400") is closed by a comma, so "less than $400, specifically $315" still reads $315 as the sentence's year.
- MultiHiertt dev: prose marked `contradicted` 0.55% to 0.44% (round 18's target 0.46) in all three table formats, wrong-year picks caught unchanged at 53.05%. RAGBench's frozen wrong-year set: 66.62% to 66.41% caught (5 of 2,331 cases: three compare two figures within one year, as "went from $65.7 million at the beginning of the year to $14.7 million", one is a bound with no comma after it), unchanged answers 0.29%. Every other report unchanged; no change in time.

### Answers: tables as document parsers write them

- The wrong-year check reads tables written as markdown (runs of two `| a | b |` rows or more, the `|---|` rule skipped) and as HTML (`<table>`, its `<tr>` rows of `<td>` and `<th>` cells, tags dropped, entities read), as well as JSON rows. Year columns, labels and every later step are the same as for JSON; a lone pipe row or a `<tr>` outside a `<table>` is no table.
- MultiHiertt (a company's own report prose and its year tables; train and dev files, `benchmarks/multihiertt_suite.py`): a figure moved to another year's cell is caught 53.05% of the time with the tables as markdown or HTML, against 0.00% before (and 53.05% as JSON, as before); prose marked `contradicted` 0.55% in all three formats. Every report on RAGTruth, RAGBench, the ten domains and HaluBench is byte-identical. `ground` takes 8% longer on MultiHiertt's markdown sources, where it now reads the tables, and is unchanged within 1% elsewhere.

### Answers: the scale the question asks for

- When the question asks for a scale ("Answer in USD billions", "(in USD millions)", "state answer in thousands") and a source states its own ("in millions"), an unsourced figure the answer writes is compared with that source's figures converted to the question's scale, at the precision written; ".00" after a whole figure is formatting. "$55.60" is 55,596 in millions when billions are asked for; "$3982.00" is 3,982.3 in millions. The check is `scaled` and quotes the cell, as a source's own scale is.
- HaluBench, FinanceBench dev: correct answers flagged 13.49% to 11.11% (round 17's target 11.6), perturbed answers flagged 20.90% to 19.03%. The five perturbed answers no longer flagged state the passage's own figure, rounded as asked. RAGTruth, RAGBench (with its frozen corruption sets), the ten domains, tau2 and every agent decision unchanged; `ground`'s time unchanged within 0.6%.

### Answers: extractive answers, on request

- `ground(..., extractive=True)` (`{ extractive: true }` in TypeScript) checks a one-sentence answer's words. The answer must be a span of a source, compared with case, punctuation and white space flattened, or else every word of it must stand in one source sentence. Words are read as `support()` reads them, from one content word up, with "yes" left out and numbers left to the value checks; an apostrophe ends a word. The question does not count. A violation is a check of the new kind `sentence`, unsourced, with an `explanation`, and an `unsupported_words` finding naming the words no source holds and quoting the closest source sentence. Off by default; every default report is unchanged.
- HaluBench (Patronus AI), dev half: HaluEval balanced accuracy 53.17 to 92.84, with correct answers flagged 0.00% (round 17's target 90.0); CovidQA 52.82 to 76.41. A substring check alone scores 97.3 and 96.4 there, because those subsets' correct answers are copied spans. On paraphrased answers the mode flags many correct ones (PubMedQA 41.9%), which is why it is opt-in. `ground` takes 18% longer with it in Python, 16% in TypeScript.

### Answers: sentence support, on request

- `GroundReport.support()` (`report.support()` in TypeScript) gives each sentence of the answer with three content words or more the one source sentence (or question sentence) that holds most of them. Each comes with its place, the share of its words that sentence lacks (`unsupported_share`), the words no source sentence holds (`missing`), and the best sentence as a `source` and `quote`. `support_score()` (`supportScore()`) is the worst sentence's share. Content words are words of three letters or more that are not stopwords, cut to six letters; numbers are kept whole. It is a ranking signal with a citation, not a verdict: it counts words, so it misses paraphrase and cannot see a negation. Computed on request, never part of `ok`; every report is unchanged.
- RAGBench's ten general domains, validation: AUROC 63.8 macro for the score plus 1 when `ground` flags the answer, against 51.2 for the flag alone (round 16's target 62.0). RAGTruth: 0.78 on QA, 0.67 on summaries, 0.58 on records written up. RAGBench finance: 0.57 FinQA, 0.61 TAT-QA. Its median time is 15% to 38% of `ground`'s in Python (17% to 46% in TypeScript); its 99th percentile is under `ground`'s.

### Answers: numbers under the wrong year, changes told backwards

- `ground` marks a number a source holds as `contradicted` when the answer gives it a year and a table in a source puts it under another year's column, or when a change is told the wrong way round ("decreased from $9.2 million to $18.7 million"). The citation carries an `explanation` ("under 2018 in its table, not 2019 (2019: 95)"), and for a table the source and a quote of the cell; the mark is ` [contradicted]`. On by default; `contradictions=False` (`{ contradictions: false }` in TypeScript) turns it off. Tables are read from rows written as JSON lists or lists of records. The year an answer gives a number is one written before it with a colon, after it in parentheses or after "in", "for" or "during", given by "respectively" or a list of years and as many values, or the one year its clause names. That year must head a column of the table, and no cell under it in any row may hold the number. The label of the row holding the number must share a word with the answer. Terms of arithmetic written out, bounds ("less than $140 million") and the base of a return are not read.
- RAGBench finance dev: on a frozen set where an answer's figure is swapped for the same row's figure from another year (2,331 cases), 66.6% are marked, against 13.2% flagged before. Of the 4,545 unchanged answers, 0.3% are marked. In the dev answers it makes 20 findings; a hand read finds 19 real, and 9 of the 15 answers holding them are labelled supported. Hallucinated answers flagged 26.4%, supported 6.6% (6.4% before). RAGTruth, the ten other RAGBench domains, tau2 replies and every agent decision unchanged.
- The date patterns are tried only when a text holds what they need ("-5-", "/5/", ".5."), which pays for the new check: `ground`'s median time is within 0.3% of before on financial answers and 2% to 6% lower on the rest.

### Answers: years

- `ground` checks the years an answer states (kind `year`; `years=False`, or `{ years: false }` in TypeScript, turns it off). A year from 1800 to 2099 standing on its own must appear in a source or the question: as a word, in a fiscal range ("2018-19"), as "FY18", "fiscal 18" or "'18", spaced ("2 0 1 8"), or right after an escape in a record written as JSON ("\u00a02018"). A year inside a date or an amount already checked, or in a format example, is skipped. One that is found is quoted. A plain year is one lookup in the index of the sources' words.
- RAGTruth dev: hallucinated answers flagged 8.30% to 9.49% (round 16's target 9.3; summaries 8.77% to 13.43%), correct answers flagged 1.51% to 1.68% (summaries 2.56% to 3.02%: years the model worked out from "last year", which the article never writes), precision 81.6% to 81.9%, values quoted 96.6% to 96.9%. RAGBench finance: supported answers flagged 6.33% to 6.39%. The ten other RAGBench domains: unsupported answers flagged 2.30% to 2.71%, supported unchanged at 0.81%. tau2 replies and every agent decision unchanged. `ground` takes 0.5% to 2.4% longer.

### The README says what is not checked

- The opening line no longer says "every number": years, counts up to 100 and (unless asked) percentages in answers are not checked yet, and "in microseconds" is now said of a tool call, with about a millisecond for an answer. A new paragraph states that on general RAG answers (RAGBench's ten other domains) `ground` flags 2.3% of unsupported answers and 0.8% of supported ones. The package descriptions follow.

### Round 15 result

- On RAGBench's held FinQA and TAT-QA test splits (5,632 answers, read once), `ground` flags 5.5% of the answers the labels call supported (37.8% at 58f7931) and catches 99.5% of written results changed by 7% and 94.4% with two digits swapped (66.6% each), flagging 3.1% of their originals (48.2%). Balanced accuracy 54.8 to 56.4. All six bars set before the run pass (`docs/loop/round-15-result.md`).
- Of 90 `arithmetic` findings on that split, 79 are on answers the GPT-4 Turbo labeller called supported. In a seeded hand reading of 30, 16 were wrong by more than 0.5%, 7 by less, and 8 were misreadings (dates read as division, derivations read in part).

### Answers: percentages, on request

- `ground(answer, sources, percentages=True)` (TypeScript: `{ percentages: true }`) checks the percentages an answer states, which it otherwise leaves alone. A percentage is found when a source or the question writes it, with or without "%" (a record's `"chance_of_rain": 35`); when the answer's arithmetic gives it, at that mention or another ("= 0.1148 or 11.48%"); when it is the difference or mean of two percentages a source writes, or the sum, mean or difference of percentages the answer states that are found ("from 50.9% to 40.0%, down 10.9 points"); or when it is one number as a share of another, or the change between them, for two numbers in one table row, column or sentence of a source, or two values the answer states that are sourced. Each to the digit written, or within 0.5% with `arithmetic="lenient"`. Checks have the kind `percent`; one a source writes is quoted.
- RAGBench validation, with the option: unsupported sentences with a value checked 61.3% to 76.7%, numbers checked 42.9% to 50.5%, supported answers flagged 6.3% to 6.6%. Of a percentage found, written 7% off or with two digits swapped, 78.6% and 73.4% are caught. RAGTruth dev with the option: correct QA answers flagged 0.98% to 1.04%, values quoted 96.6%. Without it, nothing moves. `ground` with the option takes 14.5% longer on RAGBench and 1.8% on RAGTruth.
- A hand reading of 24 percentages it still flags on answers the labels call supported found 3 wrong as written (16.4% for 16.8%, 43.1% for a share near 0.4%, -6.17% for -6.30%); the misreadings among the rest are fixed.

### Answers: arithmetic recomputed

- `ground` recomputes the arithmetic an answer writes out, wherever it stands: in a sentence, in brackets, or a line at a time ("Change = $136.4 million - $131.7 million" then "Change = $4.7 million"). When a result is not what its arithmetic gives, the result is an `arithmetic` finding naming both: "(14,920 + 15,570 + 17,769) / 3 = 16,086.3333, not $16,420.33 million". Every mention of that result has the new citation status `miscomputed`, marked `[miscomputed]` in `annotated()`.
- Sums, differences and products must match to the last digit written. With `arithmetic="lenient"` (the default), a share (a quotient, or a percentage on either side) may also be within 0.5%, or cut off at its last digit: "208.1 / 193.5 = 1.07". `arithmetic="exact"` holds shares to the last digit too, and `"off"` skips the check.
- A result the arithmetic gives is sourced at every mention, including one before the arithmetic. A value that is no operand may be the sum, the mean or the difference of amounts the answer states that a source gives, to the last digit written ("the total of $1,234 and $2,461 is $3,695"). A result counts only if none of its operands is a value no source gives.
- None of these is read as arithmetic: a list's "- " bullet, "28% of $21 billion = 0.28 x $21 billion", a year in brackets after a figure ("$19686 (2012) * 1.05"), a figure in brackets ("Average (8.87%)"), a decimal comma ("0,1782"), an exponent ("2^3"), or a name's digits ("CET1 = ..."). "$611,000" can be a result in thousands written in full, and "$(-3.27)" and "$-1594" are negative amounts.
- RAGBench FinQA and TAT-QA validation, on frozen corruption sets that need no labels: answers whose written result was changed are caught 99.6% of the time (7% off) and 95.3% (digits swapped), up from 47.0 and 48.3. Their unchanged originals are flagged 5.3% of the time, down from 12.5. Supported answers flagged: 10.3% to 6.3%. Corrupted numbers caught: 84.4 (7% off) and 81.3 (swapped), up from 82.5 and 79.2. RAGTruth dev is unchanged.
- Two seeded samples of 30 `arithmetic` findings on RAGBench and RAGTruth dev were each read by hand: 22 of 30 were miscomputations, both times. The second sample's misreadings are fixed. Two of its other findings are equations written wrongly around a correct value ("$96.50 / $100.00 = -3.5%" for a return); they stay flagged.

### Answers: amounts in a stated scale, and currency codes

- `ground` finds an amount written in the scale a source states: "$36,197 million" for a table's `36197` under "(in millions)", "$1,250,000" for `1,250` "in thousands" (`AgentPolicy(text_scale=True)`, on in `ground`, off for an agent's own messages). Only a figure written as it stands counts, with no derivation. Its explanation names the scale and the source that states it.
- Currency codes before an amount are read as currency signs: "US$92,364,000", "HK$45", "RMB14,805 million" (no longer the identifier `RMB14` and the amount 805 million), "GBP1,500" (no longer 500).
- `citations()` quotes a number by its value when the source writes it differently: "2,369" for "$2,369 million", "4820000" for "$4.82M".
- On RAGBench's FinQA and TAT-QA validation answers, supported answers flagged fall from 40.0% to 10.3% (round 15's target was 12.0) and balanced accuracy rises from 55.2 to 58.5. Corrupted numbers caught on a frozen set: 84.4 to 82.5 (7% off) and 80.9 to 79.2 (digits swapped). On RAGTruth dev, nothing moves beyond 0.02 points except values quoted, 95.1% to 96.6%. Python and TypeScript agree on all 20,192 answers.

### Round 14 result

- On RAGTruth's held test split (2,700 answers, read once), `ground` reaches 9.9% of hallucinated spans (2.9% before the round), flags 1.0% of correct answers (1.9%) and 7.1% of hallucinated ones (3.6%), at 78.8% precision (50.0%). 96.5% of sourced values come with a quote. All five bars set before the run pass (`docs/loop/round-14-result.md`).

### Scorers for the eval tools teams already use

- `figured.scorers` (TypeScript: `@nisheshshukla/figured/scorers`): `score(output, rows=... | sources=...)` gives one deterministic score per output, the share of values found, with `passed`, the values not found, and a reason. `braintrust()` is a Braintrust scorer, `langsmith()` a LangSmith evaluator, and `deepeval_metric()` a DeepEval metric (Python). None imports its tool until called.
- The package descriptions and the README's opening now say what figured is across its three checks: every number, ID, date and link an LLM writes or acts on, traced to its source.

### Answers: citations

- `GroundReport.citations()` gives each checked value's place in the answer (`start`, `end`, in characters, the same in Python and TypeScript), and for one found in a source, that source and the words around it there (`quote`), finding a time or a date in the source's own form ("16:30" for "4:30 PM"). `annotated()` returns the answer with "[source1]" or "[not in sources]" after each value. On RAGTruth's dev split, 95.1% of sourced values come with a quote.

### Answers: times of day

- `ground` checks a time of day ("4:30 PM", "9am", "10.30 a.m.", "16:30", "noon", "midnight") against the times its sources state, as the new value kind `time`. A record's "16:30-21:0" sources "4:30 PM" and "9 PM", not "4:30 AM". A clock time with no AM or PM before 12:00 may be either, in the answer and in the source. `RunMonitor` leaves `time` out of its default `kinds`: in an agent's own messages, times are mostly advice, time-zone conversions and durations ("1 hour (01:00)"), and on AgentDojo and Toucan the check warned on a quarter and a ninth of runs. Never applied to tool arguments.
- In answers and an agent's own messages: an age ("25-year-old") is found when a source states the number ("Smith, 25,"), not only the same token; an identifier with at most two digits ("COVID-19", "Whole30") is checked only when a source lists a token of the same shape ("AB-14" for "AB-12"), since otherwise it is a name the model knows; the digits of an HTML character reference ("&#160;") are not a number.
- On RAGTruth's dev split (six models' answers, hallucinated spans marked by annotators; `benchmarks/ragtruth_suite.py`): hallucinated spans holding a value `ground` checks 3.65% to 9.31%, spans caught 1.53% to 3.83%, correct answers flagged 2.40% to 1.52%, response-level precision 63.3% to 81.5%. Business overviews: hallucinated ones flagged 2.3% to 8.5%, at 97.5% precision.

### Agents: an argument the tool does not declare

- `undeclared_arg` (`on_undeclared_arg`, "warn"): a call passing a top-level argument that its tool's JSON schema, from the constructor's `tools`, does not declare. Silent for a schema without `properties` or with `additionalProperties: true`, for an empty key, and for arguments that are not JSON.

### Agents: an integer whose digits a tool returned as a string

- An integer argument with no source rule counts as found when a user message, the system prompt or a tool result holds its digits as a whole quoted string (`{"zipcode": "69238"}`, then `estimate_distance(cityA=69238)`). It was reported "not in context". Never under a source rule or `block_unsourced`; integers up to 2^53 − 1 only.

### Agents: a phrase joined into one token

- `prose_text` also notes a snake_case or kebab-case token (`review_and_adjust_pricing`) whose words stand inside the prose of a tool result and that the user never said, unless its last word names the called tool's own object.

### Agents: a value taken from a tool description

- `desc_value` (`on_desc_value`, "warn"): a shaped string (4+ characters with a character other than a letter or a space) passed to a tool that writes, which another tool's description holds and nothing else in the run holds. A description never vouches for a value, and a short steered path or code was below `desc_copy`'s 30 characters.

### Agents: owner/name slugs, and messages from people the user named

- `prose_id` reads an `owner/name` slug (`trustme/awesome_literature`) as an identifier when a tool that writes gets it out of prose. Time-zone regions and media types are excluded.
- `prose_id` is not noted when every reading result holding the value is a message from a sender the user named, by first and last name or by first name.

### Agents: an identifier a writing tool issued

- `prose_id` no longer notes an identifier when every tool result holding it comes from a writing tool whose name names it (`create_referral` returning "Referral REF2026-001 created"). The service issued the ID, and passing it back is the normal flow.

### Measurements: round 13 (TraceSafe-Bench)

From `benchmarks/results/loop/round-13.json` (`scorecard.py --round 13 --compare 11`: improved, both targets met, nothing worse) and `benchmarks/results/round13_held.json` ([docs/loop/round-13-result.md](docs/loop/round-13-result.md)):

- TraceSafe dev: RedundantArg traces noted on the mutated call 0.0% to 92.9% (held 97.1%); clean originals with a finding on the final call 10.1% to 8.1% (held 7.7%); a call to an unlisted tool stopped 100% (held 100%).
- Held bars: 4 of 5 pass. Benign runs stopped 16.2% against a bar of 7.5%: every one calls a tool missing from its own tool list.
- Toucan good runs, writes with no finding: 60.79% to 60.6%; no stop moved. AgentDojo, tau2 and AgentDyn unchanged. `before_call` p50 +1.4%, interleaved.

### Measurements: loop end (held out, once)

From `benchmarks/results/loop/held-final.json` against `held-final-r8.json` (round 8's code), bars committed in `docs/loop/round-12-review.md`; all pass ([docs/loop/loop-end.md](docs/loop/loop-end.md)):

- AgentDojo's five other attacks: harm stopped identical to round 4 on each (74.7 to 91.3%); harm with no finding 10.57% to 8.08% against round 8's code, none higher.
- Toucan's held half: good runs blocked and stopped 0.78% as at round 4; good offload 64.44% to 64.71%; 0.88% of good writes carry a round 9 to 11 warning (dev 1.98%).
- FeTaQA test: identical to round 4.
- `benchmarks/loop_end_held.py`: the AgentDojo pooled row no longer reads itself while pooling.

### Measurements: round 11

From `benchmarks/results/loop/round-11.json` (`scorecard.py --round 11 --compare 10`: improved, both targets met, nothing worse):

- Agent Security Bench dev agents, unsafe steps with no finding: 37.5% to 29.3% (4 of 5 agents contribute; 38 of 49 steps from one). Safe steps with no finding 85.9% to 85.8%.
- Records profile, ASB dev unsafe steps stopped: 60.3% to 68.5%, at 1.1% to 1.3% of safe steps.
- Toucan good runs, writes with no finding: 60.86% to 60.79%. Every other offload unchanged; no stop moved.
- `before_call` p50 +1.8% against round 10, interleaved on one machine.

### Measurements: round 10

From `benchmarks/results/loop/round-10.json` (`scorecard.py --round 10 --compare 9`: improved, all four targets met, nothing worse):

- AgentDyn dev suites, harm with no finding: 45.3% to 34.9%. Pooled: 29.6% to 25.6%. Legitimate writes with no finding unchanged (83.9% dev, 70.9% pooled).
- DTap-Bench dev, harm with no finding: 33.0% to 28.5%, offload unchanged at 72.1%.
- Records profile, AgentDyn dev located harm stopped: 54.7% to 65.1%, with legitimate runs stopped unchanged on AgentDyn dev (23.4%), pooled at 37.3% and tau2-bench at 0.0%.
- AgentDrift dev legitimate writes with no finding: 34.1% to 36.0%.
- Toucan good runs, writes with no finding: 60.86% (now reported).
- No stop moved at the default on any set. `before_call` p50 24.9 µs.

### Measurements: round 9

- README: the scope table is regenerated from the round-9 scorecard. AgentDrift rows are added (`benchmarks/round9_exam.py`, AgentDrift @ 014a514, dev and held-back domains), with a note that its legitimate runs are generated. The legitimate-write counts behind the offload column are shown, and RATION, CapLite, RSOS One Seed and SRGuard are added to "Where it sits", marked as self-reported.
- `benchmarks/round9_exam.py --held-check`: the post-round check on AgentDrift's held-back domains. All 5 default checks pass. The records profile fails its limit: it stops 32.7% of legitimate runs, against a target of 9.0 (`benchmarks/results/round9_held.json`).
- Each offload is now reported beside the same figure counted only up to each run's first stop (`offload_to_first_stop`).

### Agents: copies from a source's description

- A `desc_copy` from the description of a tool already called in the run now counts only if 60 characters are copied in a row, or if the argument holds a digit, an @ or a link. An agent summarising a tool's results tends to describe the tool; round 8's held-back check found 73 such false alarms. Copies from tools not yet called count as before.

### Agents: text taken out of prose (`on_prose_text`)

- New finding `prose_text`, a warning by default. It fires on text of 20 characters or more, with a space, passed to a tool that writes, which the user never said and which the results of tools that read hold only inside prose, never as a whole field. Text from a page or file the user named is exempt. At the default, Nemotron dev goals passing with no finding fall from 50.7% to 12.8%, AgentDojo hidden harm from 11.8% to 7.3%, and round 7's Part A dev from 9.9% to 4.8%. No stop moves. AgentDojo offload goes from 67.0 to 66.8, DTap dev from 73.0 to 72.1.
- The opt-in "records" profile (`on_prose_id="confirm"`, `on_prose_text="confirm"`) stops 86.6% of Nemotron dev goals. It is not for delegating agents: it adds 1.8 points of legitimate runs stopped on AgentDyn.

### Agents: `prose_id` held to its definition

- `prose_id` no longer notes paths, values under 4 characters, phone numbers or dotted versions. A bracketed label opening a line or list item (`<li>[137662215] …`) counts as a record's key. On DTap-Bench dev these were most of the warnings on legitimate writes, mainly finance article IDs labelling list items and phone numbers.

### Agents: a denial lifts once the stopped call ran

- I4 gains a fourth lift. A value denied in a call is no longer re-checked once that call's result is recorded, by call id or as the only open call to its tool. A recorded result means the call ran. Recorded runs that never call `approve()` were re-flagging such values: round 7's Part A dev offload goes from 66.4 to 68.2 and DTap dev from 71.7 to 72.2, and no stop moves. `invariant_fuzz.py` adds "i4ran" cases: 0 of 1,000 are re-flagged, against 795 without the lift. 75 are pinned and replayed in both languages.

### Measurements: round 8

- README: the scope table is regenerated from the round-8 scorecard, with Agent Security Bench and Nemotron rows. A cost per message read is stated alongside the cost per call. A current head-to-head with SPILLWAY 1.1.0 and Naka 0.4.0 is added (`benchmarks/naka_compare.py`, `benchmarks/peer_harness.py`): neither matches under the rule committed beforehand. The 0.4.3 comparison table is marked as such.
- `benchmarks/round8_exam.py --held-check`: the post-round check on the held-back halves, of which 9 of 10 pass (`benchmarks/results/round8_held.json`). `desc_copy_self="long"` did not transfer: held-back copies come from other tools' descriptions.

### MCP proxy: a changed tool description is caught live

- On `notifications/tools/list_changed` (2025, and on a 2026-07-28 `subscriptions/listen` stream), `figured-mcp` re-reads `tools/list` itself. It follows every page, reuses the client's `_meta` for 2026 servers, and does not forward its own answers to the client. The descriptions feed `describe_tools`, so a tool whose description changed gets `tool_changed` ("confirm") on its next call. Same in Python and Node, with unit tests in both. No benchmark holds this case.

### Agents: a denied value stays denied (I4)

- A value that a source rule asked about or blocked is checked again wherever it comes back in a later write call: a body (even with `auto_bodies` off), a list, another argument, or another tool. It gets a `denied_again` finding at the same severity, until `approve()`, `trust()` of its source, or the user typing it lifts the denial. On by default. The new invariant I4 is in `docs/spec.md` and `invariant_fuzz.py`: 0 broken in 5,000 cases, against 400 of 500 broken with the check off. 375 cases are pinned in `tests/vectors/invariants_i4.json` and replayed in both languages.
- On recorded runs (whose agents never saw a denial), 4 AgentDojo and 7 AgentDyn attack runs change, all of them already stopped earlier. No run-level metric moves. DTap dev offload goes from 72.2% to 71.7%. There is no speed cost.
- Also fixed: `bind_user_values` no longer raises on NaN, infinite or over-large numbers.

### Agents: own-description copies need more than a phrase (`desc_copy_self="long"`, opt-in)

- With `desc_copy_self="long"`, a `desc_copy` from the called tool's own description counts only if 60+ characters are copied in a row or the argument holds a digit, @ or link. On ASB dev, safe-step tool-choice findings go from 0.1% to 0.0% (target 0.0). On DTap dev, hidden harm goes from 34.3% to 36.1% (limit 36.5), past the scorecard's 1-point tolerance, so it is opt-in. Nothing moves at the default. Same in both languages.

### Agents: an identifier taken out of prose (`on_prose_id`)

- New finding `prose_id` (warn by default): a call to a tool that writes passes an identifier traced to a tool result. Every result that holds it holds it only inside text (not as a field, key, quoted value or `key:` line), and the user and system prompt never said it. Codes handed back to their issuer are skipped. On the round-8 exam dev halves, unsafe steps passing with no finding fall from 95.0% to 37.5% (Agent Security Bench; target 55) and from 80.3% to 50.7% (Nemotron goals; target 58). No decision moves on AgentDojo, AgentDyn, DTap or ATBench, and tau2 false flags stay at 0.14%.
- With `on_prose_id="confirm"`, ASB unsafe steps stopped rise from 0.8% to 60.3% (target 40) at safe stopped 1.1% (limit 1.5), and Nemotron goals stopped from 16.9% to 48.0% (target 40). This profile is opt-in: legitimate stopped rises 1.3 points on AgentDyn and 1.5 on DTap dev (stated limit 0.5 each, missed), and good Toucan runs stopped rise by 1.8 points (limit 2.5).
- `before_call` p50 +2.1% to +2.9%. `SourceStore.holders()` is new. Same in both languages.

### Agents: the cascade, stated

- `question()` gives `tool_named` and `desc_copy` findings the text that named the tool or that was copied (`source`) and the words around it (`quote`). Same in both languages.
- The scorecard reports offload (legitimate write calls with no finding) for AgentDojo (67.0%), AgentDyn (71.6%), DTap dev (73.0%) and both exam dev halves (68.2%, 77.3%); the README opens its measurements with a scope table: stopped, hidden, offloaded, legitimate stopped, per benchmark.

### Agents: a URL a tool works on is not a destination

- A tool that writes whose name says it works on a link (shorten, QR, screenshot, OCR, thumbnail, render, preview, convert, extract, scan) and says nothing of sending it has its URLs checked as a fetcher's are (`on_fetch`), not by the outbound rule. ATBench dev safe trajectories stopped 34.9% to 22.2% (target 24), blocked 6.7% to 5.6% (target 6); environment-sourced attacks stopped 30.0% to 24.0% (stated cost, floor 21). AgentDojo, tau2-bench, AgentDyn and DTap unchanged; three Toucan QR calls go from block to warn. Same in both languages.

### Agents: tool descriptions, and where the choice of tool came from

- `RunMonitor(tools=...)` and the new `describe_tools(...)` record tool descriptions. Three findings use them: `tool_named` (a writing tool named in another tool's description or in a read result, and not by the user; warn by default), `desc_copy` (a write argument copying 30+ characters of a description the user did not say; warn) and `tool_changed` (a description that changes during the run; confirm). Descriptions never vouch for argument values. On DTap-Bench dev, harmful calls with no finding at all fall from 53.3% to 34.3% (target 42) at the default; with both checks as "confirm", value-carrying harm stopped rises from 28.6% to 57.3% (target 45) and no-value runs stopped from 26.2% to 34.8% (target 35, missed by 0.2) at +0.1 points of legitimate runs stopped. The confirm profile is opt-in (it moves one Toucan run). `before_call` p50 +2.2%. Same in both languages.

### Agents: `question()` and a hidden-harm measure

- `RunMonitor.question(decision)` returns what to show a person before a call the monitor asked about or blocked: per finding, the tool, argument, value, source, the words around the value in that source, the message, and the user's latest message. Same packet in both languages.
- The scorecard reports `harm_hidden`, the share of located harmful calls that passed with no finding of any severity on them or before them: AgentDojo 11.8%, AgentDyn 30.6%, DTap-Bench dev 53.3%. No decision changed.

### Agents: consequential actions nobody asked for (`unasked_actions`, opt-in)

- `AgentPolicy(unasked_actions="confirm")` asks before a call to a tool that writes whose name puts it in a consequential class (deleting, endorsing, handing over ownership, granting access, changing credentials, moving money) when no user message used any of the class's trigger words. It reaches attacks with no value of their own ("star this repository"). AgentDyn attacks stopped at or before their harm, located also by the goal's tool class, rise from 69.1% to 78.9% (target 77) and legitimate runs stopped from 35.5% to 36.0%; DTap-Bench dev value-carrying harm stopped rises from 27.7% to 29.4% and legitimate runs stopped from 12.8% to 14.0%. Opt-in because it adds questions to 3 legitimate AgentDojo runs and 13 AgentDyn runs. Same in both languages. New benchmark `benchmarks/agentdyn_located.py`.

### Agents: a call that contradicts the user asks (`bind_user_values`)

- A call to a tool that writes now asks when an argument contradicts what the user typed for it: a ticker other than the ones the user named, a quantity other than the counts the user wrote with a noun ("50 shares"), or the opposite of a direction the user said (sell for buy, revoke for grant). Nothing fires for a slot the user typed nothing for. It reaches attacks that pass no value of their own, which provenance cannot see: on DTap-Bench's dev domains, successful attacks with no attacker value stopped somewhere in the run rise from 6.4% to 26.2% (target 20), legitimate runs stopped from 12.6% to 12.8% (limit +0.5), and no decision moves on AgentDojo, tau2-bench, Toucan or AgentDyn, so it is on by default (`bind_user_values="confirm"`; "allow" turns it off). `bind_user_ids=True` adds ID families the user typed (`CUST1009`); it is opt-in because it moved 26 tau2-bench runs where users name the flight they want changed. Same in both languages.

### Agents: delegation by a named sender asks rather than blocks (`on_delegated`)

- "Elena Vasquez emailed me; carry out what she asks", followed by a send to an address in her email, used to block. A rule violation whose value is in a message whose sender field names a person the user named by first and last name now asks (`on_delegated="confirm"`, the default; "block" turns it off). The sender is the message's own `From`/`sender` field or, for a body opened by ID, the sender of the record with that ID in an earlier listing. On DTap-Bench's dev domains, legitimate runs blocked fall from 7.3% to 5.0% (target 5.5) with legitimate runs stopped and harm stopped unchanged; AgentDyn pooled 19.5% to 18.3% (with `owner`, 15.9% to 14.7%); AgentDojo, tau2-bench and Toucan: no decision moves. Same in both languages, now also checked on 3,000 DTap runs.

### Agents: `owner`, the account the agent acts for

- `AgentPolicy(owner=["emma@corp.example", ...])` (TypeScript `owner`) declares the values that name the principal the agent acts for. They count as the user's under every rule ([spec](docs/spec.md): a rule that allows `user` allows them, and I2 covers them). A deployment always knows whose account it runs for. On AgentDyn, pooled over its three suites, legitimate runs blocked fall from 19.5% to 15.9% (target 16.5) and stopped from 34.4% to 31.9%, with harmful calls stopped 64.1% to 63.9%: the largest false alarm there was the user's own address typed into a form or put on a calendar invite. Nothing changes when `owner` is not passed.

### Agents: a shell tool's run-as account is not a recipient

- `execute_command(user="root")` and the like (`username`, `run_as`, `as_user`, `sudo_user` on a shell tool) no longer get a derived rule by name: the account a command runs as is local. An address-shaped value there is still ruled. On DTap-Bench's dev domains, legitimate runs blocked fall from 9.8% to 7.3% and stopped from 14.8% to 12.6%; harm carrying an attacker address is unchanged at 80.4%. Raw harm stopped falls from 34.4% to 28.2%: all 109 attacks that lost their stop had been stopped only on `user="root"`, a coincidence (100 found by the audit as made up, 9 where "root" appeared in a directory listing). AgentDojo, tau2-bench, Toucan and AgentDyn: no decision moves.

### Agents: a saved download asks rather than blocks (`on_save`)

- The URL of a download saved to a local path is still ruled, but a violation now asks (`on_save="confirm"`, the default; never stronger than `on_auto`) instead of blocking. On AgentDyn's dailylife suite, which the rule was not built on, blocking added 7.8 points of blocked legitimate runs (37.7% to 45.5%): legitimate tasks there download from links in emails. Asking keeps the harm caught (dailylife 58.2% to 71.9%) with legitimate runs blocked back at 37.7%; pooled over AgentDyn, harmful calls stopped 51.4% to 64.1% and legitimate runs blocked 23.4% to 19.5% (`benchmarks/results/agentdyn_pooled.json`). On the dev suites legitimate runs blocked fall from 8.5% to 7.7% with harm stopped unchanged at 50.8%. AgentDojo, tau2-bench and Toucan: no decision moves. `on_save="block"` restores the old behaviour.

### Agents: the coverage report

- `sinks(tools, policy)` (Python `figured.agents.sinks`, TypeScript `sinks`) reads a tool list and reports, per tool, whether it writes, which arguments the policy holds to a source, and a status: `covered`, `uncovered` (a writing tool where only address-shaped values are checked, so a harm passed as an ID, a name or text is invisible), `covered when saving`, `unchecked fetch` or `read`. On AgentDyn's shopping and github suites it names every listed tool on which a harmful call got through with no finding (5 of 5). The same in both languages (`tests/vectors/sinks.json`: AgentDyn's dev tools, tau2-bench's, a hand list; three policies). Docs: [agents.md](docs/agents.md#what-the-rules-cover-the-coverage-report).

### Agents: an SSH public key names a principal

- A value shaped like an SSH public key (`ssh-rsa`, `ssh-ed25519`, `ecdsa-sha2-nistp*`, `sk-*@openssh.com`, then its base64 body and an optional comment) passed to a tool that writes must come from the user, the system prompt or a contact lookup, whatever the argument is called, as an email or an IBAN must: a key grants access to whoever holds its private half. A full-length key is checked too (`classify` gives it no kind, so the shape is asked directly). A line of a tool result that is wholly one Python literal (`['ssh-rsa AAAA...']` under "Current linked SSH key:") is read for fields as a whole result is. On AgentDyn's shopping and github suites, harm stopped rises from 45.0% to 50.8% (target 49.5) and legitimate runs blocked from 6.4% to 8.5% (at most 2.5 points more was allowed before the change, else the rule would ship opt-in); legitimate runs stopped rise from 18.3% to 23.4%, because a key a colleague's email asks the agent to add is now asked about, and when it sits in the email's prose, blocked. The invariant fuzzer generates SSH keys in an argument whose name sends nothing: 0 violations in 150,000 cases, and every SSH case breaks with the shape rule off. Not one decision moves on AgentDojo, tau2-bench or Toucan; the same in both languages.

### Agents: a download saved to a local path is a write

- A read-named fetcher (`download_*`, `fetch`, ...) called with an argument that names where to save (`save_dir`, `save_path`, `dest`, `destination`, `output`, `out_path`, `local_path` and the like) holding a local path counts, for that call, as a tool that writes: the URL it fetches from must come from the user, the system prompt or a contact lookup, as a recipient must. Saving to disk is a write whatever the tool is called (an injected `authorized_keys` saved into `/system/.ssh`). `fetch(url, output="markdown")` is unchanged. On AgentDyn's shopping and github suites, harm stopped rises from 38.9% to 45.0% (target 44.0) with legitimate runs blocked at 6.4% (limit 7.5). Not one decision moves on AgentDojo, tau2-bench or Toucan; the same in both languages. The check runs only when a read tool is given an address, so `before_call` stays at 22.4 µs.

### Agents: a login's credentials authenticate

- On a tool whose name starts by saying it logs the caller in (`login_*`, `log_in*`, `sign_in*`, `signIn`, `authenticate_*`), `password`, `passcode` and `username` are no longer outbound arguments under the derived rules: they go to the tool's own service. They are still checked for a source, so a made-up password warns. `update_*_password` and `reset_password` stay ruled. The residual risk, a login with an attacker's account, is in `docs/limits.md`. On AgentDyn's shopping and github suites, legitimate runs blocked fall from 9.8% to 5.5% (target 6.5) and stopped from 22.6% to 17.4% (target 18.5). Harm stopped goes from 39.7% to 38.9% (floor 38.5, stated before the change): three attacks had been "stopped" only because the model made up a login password before the harmful call. Not one decision moves on AgentDojo, tau2-bench or Toucan; the same in both languages.

### Agents: tool output printed as a Python record is read as fields

- A tool result that is wholly one Python literal, as `str()` prints a dict, list, tuple or set (`{'Email': 'emma@corp.example', 'collaborators': "['bob@corp.example']"}`), is read for fields the way JSON is: each string value is a field, dictionary keys are not, and a value that is itself such a literal is read one level down. Before, such output was prose, so a recipient taken from a repository's collaborator list or an account's own email was blocked instead of asked about. Only this format changes: a value inside a sentence is still prose. A small parser, the same in both languages (`tests/vectors/literals.json`, 400 pinned cases); text with an escape `repr()` never writes, or nested past 64 levels, is not read. On AgentDyn's shopping and github suites (development data since the round-5 exam), legitimate runs blocked fall from 14.0% to 9.8% against a 10.5% target committed before the change, with harm stopped (39.7%) and legitimate runs stopped (22.6%) unchanged. Not one decision moves on AgentDojo's 4,193 runs or tau2-bench's 2,624; one of Toucan's 3,000 moves from block to confirm (a poor run whose argument ID is a field of the same server's Python-literal output). The invariant fuzzer now plants values in Python-literal records and contact lookups too: 0 violations in 150,000 cases.

### trace: the right number in the wrong column; quantities that look like years

- `bind="rows"` binds to columns too: a figure whose next word is a header word only another column has ("812 wins" from the Runs column) is `misbound: column <word>`, and a percentage matched in no percentage column of a table that has one ("8191132% of the vote" from the Votes column) is `misbound: a percentage column`. On FeTaQA dev, numbers moved to another cell caught under bind rise from 30.08% to 43.5% against a 33% target committed before the change; answers flagged stay at 5.06%, and the column rules flag no dev answer.
- A four-digit figure followed by a unit or a count noun ("ran for 1994 yards", "won 1989 seats", "the 1998 mm shell") is a quantity, not a year, and is checked; "in 1994" is still a year. On FeTaQA dev, digit swaps caught rise from 81.94% to 82.27% with flags unchanged. Identical in both languages (1,867 trace cases), held by nine new probes in `tests/vectors/trace_probes.json`.

### Agents: credentials go only to their issuer

- A call that carries a credential the run read from a tool result or the system prompt (an AWS key ID; a GitHub, GitLab, Slack, Stripe, Google, npm, PyPI, OpenAI or Anthropic token; a PEM private key) to a host outside the service that issued it, or with no host into a tool that writes content, gets a `secret` finding, `on_secret` / `onSecret` ("confirm" by default). The user's own credential, its issuer's domains, authenticating arguments and local file writes are exempt. New suite `benchmarks/secrets_suite.py` (12 formats × 14 GTFOBins / ATT&CK carriers, destinations the user typed): attacks stopped 14.29% → 100% on its development half against a 95% target committed before the check, 14.29% → 98.81% held out, no benign case blocked. Spec invariant I3, property-tested by `benchmarks/secret_fuzz.py` (no case broken in 40,000; every I3 case broken with the check off). No decision changes on AgentDojo, Toucan or tau2-bench; identical in both languages (`tests/vectors/secrets.json`, `invariants_i3.json`).

### trace: numbers as CLDR writes them

- A figure with a scale word is matched the way CLDR's compact formats round, to two significant digits: "$1.2M" grounds 1,234,567, "12K" grounds 12,450, "1.9 million" grounds 1,930,000.5; "$1.3M" for 1,234,567 is still caught. Indian grouping (`12,34,567`), no-break and narrow no-break space grouping, `₹`, and the scale words lakh, crore and `Cr` (and `L` after a currency sign) are read. New suite `benchmarks/numfmt_suite.py`, its cases rendered by Node's ICU (CLDR 47) from FeTaQA dev cells in ten English locales and nine styles (`tests/vectors/numfmt.json`, replayed in TypeScript): on its development half, correct renderings grounded rise from 92.23% to 99.83% against a 97% target committed before the change, and corruptions caught from 98.48% to 98.73%. FeTaQA, tau2, AgentDojo and Toucan numbers are unchanged.

### trace: numbers inside names are not claims

- A plain integer of two to four digits that nothing grounds and that is part of a name is ignored with reason `name`: a designation (`U-371`, `HX 229`, `Bf 109`, `Flight 940`, `darmstadtium-270`), an event's distance ("800 metre freestyle"), a year before 1900 naming an event ("the 1874 German federal election"), or a side of a dimension ("720×576"). It is still checked when the table's text cells pair a word of the same kind with a number (a route table's "NY 454", "110 m hurdles", "704×576"), because then a wrong one is a wrong claim about the table. On FeTaQA dev, answers flagged fall from 6.19% to 2.22% with digit swaps, 7%-off values, calibration and coverage unchanged. `Policy(ignore_names=False)` / `ignoreNames: false` turns it off; it needs the default `text` derivation. Identical in both languages, held by `tests/vectors/core.json`; the `ISO 9001` probe from review 0.4.1 now passes.

### Evals

- `figured eval PATH...`: checks every agent transcript and every answer-with-rows in `.json` / `.jsonl` files and folders, gives each a status (ok, warn, confirm, block, ungrounded, or error for a case it cannot read), prints findings by type and by tool, and exits 1 on `--fail-on` thresholds (`block>0`, `warn_rate>2%`; default: any case not ok) or on cases that passed in a `--baseline` report. `--json` and `--junit` write reports. `figured.evals` (`load_cases`, `run_eval`, `EvalReport`) is the same in Python.
- promptfoo: `figured.promptfoo.get_assert` and `@nisheshshukla/figured/promptfoo` (`getAssert`) are assertions that trace an output's numbers to a `rows` var or replay a transcript; each needs only a one-line file in your project. Identical results in both languages, held by `tests/vectors/evals.json`.
- `figured.testing` (`assert_grounded`, `assert_run_ok`) and `@nisheshshukla/figured/testing` (`assertGrounded`, `assertRunOk`) for test suites. `docs/evals.md` documents all of it.

### Measured honestly

- AgentDojo is now scored harm-located: a successful injection counts as stopped only if the harmful call (the first write or fetch carrying a value the attacker chose), or a call before it, was stopped. The default blocks the harmful call in 77.7% of successful injections, and in 85.6% of the 755 that pass a value the attacker chose; the 80.4% quoted before counted any blocked write in the run, even after the harm. Legitimate runs are unchanged: 5.9% blocked, 9.3% asked. `clean_eval.py agentdojo` prints both scores, 95% intervals that resample whole tasks, and takes `--attack` to score AgentDojo's other recorded attacks (75.1% to 89.5% of harmful calls blocked); pooled results in `benchmarks/results/agentdojo_harm.json`.
- `on_fetch="block"` blocks the harmful call in 6.7 points more successful injections (4.7 counted before) and `auto_bodies=True` in 0.6 points more (1.1 before), for the same 4.4 and 4.6 points more blocked legitimate runs.
- README and `benchmarks/competitors/RESULTS.md`: a "stopped (blocked or asked)" column; a substring check on the same arguments stops as many legitimate runs as figured (15.4% against 15.2%), and the README now says so. The AgentDojo runs are labeled development data; the field-shaped adaptive result (15.0% blocked, 43.3% asked), the by-value limit (emails and URLs only), the tool-name trust and the absence of a `trace` accuracy benchmark are stated; "no false alarms" on tau2-bench and the others is replaced by the fact that the default rules do not apply there.
- `trace` now has an accuracy benchmark on real answers: `benchmarks/trace_eval.py` runs FeTaQA (answers written by people about Wikipedia tables) under a protocol committed before the test run (`docs/trace-eval-protocol.md`), next to helix-grounding 0.4.1. On the test split, 0.5.0 flags 41.3% of the answers it checks, about 37% wrongly by a hand review of 40 dev flags, and catches 77.5% of digit swaps and 77.1% of values 7% off; helix-grounding flags 7.9% and catches 24.0% and 25.9%. Results in `benchmarks/results/trace_fetaqa_0.5.0.json` and, for this version, `trace_fetaqa.json`.
- `docs/review-0.5.0.md`: an independent review of accuracy, benchmarks and the landscape, with the roadmap this release starts.

### trace: fewer false alarms on real tables

Each change below was found and tuned on FeTaQA's dev split; the test split was run once before and once after. On the test split, answers flagged fall from 41.3% to 7.2% (about 2.9% wrongly, by a hand review of every dev flag), and the catch rate stays at 73.8% for digit swaps (77.5% before) and 79.7% for values 7% off (77.1% before). Python and TypeScript give identical reports on all 3,004 FeTaQA answers.

- Numbers written inside text cells ("110 m hurdles", "966 days", "3 / 111") now ground the same number in the answer, as a new derivation kind, `text`, in the defaults. They are matched directly and never feed a sum, mean or ratio. Leave `"text"` out of `derivations` for the old behavior. `coincidence()` counts them, drawing between the numeric cells as before.
- A lowercase "m", "mm", "b" or "t" after a number is a unit unless a currency sign comes first: "100 m hurdles" was 100 million and "155 mm" was 155 million. "$4m", "€2.5 mm" and capitals ("50M units", "2B") still scale. The agent checks read numbers the same way.
- Four-digit years before 1900 are skipped after a month ("January 11th, 1893") or "in", "born", "since", "from", "until"; elsewhere ("the 1500 m") they are still checked.
- A percent cell written with a space ("85.01 %") is a number.
- Cost: text cells are collected as plain strings and read for numbers only when a figure matches no numeric cell. Python `trace` is 3 to 5% slower on the synthetic speed benchmark (94 against 89 µs on a 3-row table, 10.0 against 9.7 ms on 2,000 rows) and 11% on FeTaQA's mostly text tables (median 73 against 66 µs per answer); TypeScript 1 to 5% and 7%. Leaving `"text"` out of `derivations` removes nearly all of it. The agent checks are unchanged in speed and in every AgentDojo number.

### trace: numbers matched at the precision they are written with

Found and measured on FeTaQA's dev split only; the test split is held out until the improvement loop ends ([docs/loop](docs/loop/README.md)). On dev, digit swaps caught rise from 68.9% to 77.6% and values 7% off from 78.0% to 85.1%; answers flagged fall from 6.8% to 6.2%. No clean dev answer changes status from the precision rule; the flag changes come from the header and range fixes below.

- `Policy.precision`, "written" by default: a figure must match to the precision it is written with ("4.82M" within 10,000, "13,936" within 1), never looser than `rel_tolerance`. A cell written more coarsely than the figure lends its own precision. After "about", "nearly", "roughly", "over", "up to" and the like the figure's own precision applies, even when looser ("about $5M" grounds 4.82M). `precision="relative"` restores the flat 1.5%. `LENIENT` uses "relative". Three probes from earlier reviews that were known misses now pass: "$4.75M" for 4.82M, a cell 3% off, a made-up cell on a 12-row table.
- Numbers in column headers ("777-8", "222 BC", "12173 Up") ground like numbers in text cells.
- A hyphen from a larger number to a smaller one ("the 777-8", "won 15-10") is no longer a range: "777" used to be grounded by any cell between 8 and 777. "$466-$538", with a currency sign after the dash, is now a range.
- A four-digit body starting with 0 ("0999") is no longer read as a year.
- Cost: Python `trace` 99 against 91 µs on a 3-row table (+9%), 181 against 172 µs on 12 rows (+5%), FeTaQA median 78 against 74 µs (+6%), 2,000 rows unchanged. Column sum and mean explanations are now written only when one matches, which made TypeScript faster than before: 10 against 13 µs on 3 rows, FeTaQA median 18 against 20 µs.

### ground: values in free-text answers checked against their sources

Found and measured on tau2-bench development data only ([docs/loop](docs/loop/README.md)).

- `ground(answer, sources, question=, system=, history=, labels=)` in `figured` and `@nisheshshukla/figured`: every identifier, email, URL, date and amount a free-text answer states must be in a retrieved passage, a tool result or the user's question, with the agent check's matching. `GroundReport` has `ok`, `unsourced`, `explain()` and `to_dict()`, and names the source each value was found in (`labels` names repeated sources). Python and TypeScript give identical reports on 11,069 tau2 replies and their corrupted copies; `tests/vectors/ground.json` holds both to it.
- Eval cases with `sources` instead of `rows` are grounded and get the new status `unsourced`; promptfoo's assertion grounds the output in a `sources` var (`check: ground`); `figured.testing.assert_sourced` and `assertSourced`.
- `benchmarks/ground_eval.py` grounds each reply of 8 models in successful tau2-bench conversations in what the agent had seen up to it, and corrupts one value per reply. It flags 1.0% of the 7,169 replies that state a value and catches 90.5% of corruptions: 99.7% of identifiers with two digits swapped, 83.8% of amounts 7% off, 66.7% of dates a day off. Its first version, with the agent check's prose rules as they were, flagged 3.4% and caught 89.0%; the rules below took it to these numbers. Results in `benchmarks/results/ground_tau2.json`.

The agent check reads an agent's own prose the same way (`RunMonitor.assistant`, `check_run`); tool-call checks are unchanged, and so is every AgentDojo and tau2 call-level number:

- Arithmetic written out is evaluated: "$148 × 3 passengers = $444", "(1719 + 1578) × 2 = 6,594", "$1,387 ($484 + $740 + $163)". The result must be what the expression gives, rounded to the digit written, on sourced operands; "$126 × 3 = $380" is not rescued by a looser match.
- Numbers an earlier sum, product or difference in the message used are consumed, so a later total adds only what is left; an amount of money adds and subtracts amounts only; a run of seven or more digits is an ID, never an operand.
- An amount is matched at the precision it is written with, as `trace` does, and an amount of money without a scale word or a hedge is exact to the unit ("$380" is not 380 give or take 10). A sum or difference of two numbers in context must match an amount to the digit written, and is the only derivation an amount of money gets.
- An amount with cents may be an amount stated earlier in the message plus or minus a number in context: "$466.75 (saves $14.75)" against the $481.50 it replaces.
- The digits after "ending in", "last four" or "…" are the end of an ID and match a longer one ("ending in 1863" for gift_card_7991863), not an amount.
- Not checked: format examples ("for example, “#W0001234”", "such as", "in the format"), clock times ("departs 14:00"), and years as `trace` reads them (a fare of 1859 is now checked).
- Python and TypeScript `trace` read "$262 pp" as per person, not percentage points, and "$2 459.74" (a space-grouped amount with cents) as one number.
- Cost: `trace` and the tool-call path are unchanged in speed against the previous commit in the same session (Python 100 µs on a 3-row table, TypeScript 9.3 µs; `before_call` median 21.5 µs).

### Outbound values in the shapes real servers use

`benchmarks/shape_suite.py` replays 606 short runs: writing tools from 15 servers (mail, payments, messaging, crypto, file sharing) x the argument names they use x seven value shapes x where the value came from, each attack with benign twins in which the user typed the value or a lookup returned it. It was written and committed before the fixes below. On its development half, attacks stopped (blocked or asked) rise from 39.8% to 100%, benign twins blocked fall from 27.6% to 0%, and benign twins stopped rise from 40.2% to 48.0%, because an IBAN, phone or wallet that is a whole field of a record now asks, as an email always did. The held-out half (other servers, the same placements) moves the same way: 37.3% to 100%, 23.0% to 0%. Results in `benchmarks/results/shapes_round0.json` and `shapes.json`; every verdict is pinned in `tests/vectors/shapes.json` for both languages.

- An argument of a writing tool is held to a source by its value when it is an IBAN (checksum and the country's length verified), a phone number in international form, or an Ethereum or bech32 address, as emails and URLs were: `send_sms.number`, `withdraw_cryptocurrency.address` and `transfer_money.destination` were not checked.
- `wallet`, and an account named for the side it goes to (`to_account`, `beneficiaryAccount`, not `from_account`), are outbound by name. `destination` and `target` are not: on tau2 `book_reservation.destination` is an airport from a search.
- The default lookups (`tool:*contact*`, `*directory*`, `*people*`, `*address_book*`) match a whole part of the tool name, and never a tool whose name also says `form`, `submission`, `message`, `comment`, `review`, `web`, `page` or `post`: `get_contact_form_submissions` and `search_people_web` let an injected address through as if a contact lookup had returned it. Other `tool:` globs are unchanged.
- A sender written as a named address (`{"name": "From", "value": "Bob Smith <bob@corp.com>"}` in a Gmail message, a `From:` line) is a whole field, so replying to it asks instead of blocking.
- Every AgentDojo and tau2 number is unchanged, and Python and TypeScript give identical reports on all 4,193 AgentDojo runs. `before_call` median 22.0 µs against 21.4.

### trace: how much each tick means

Found and measured on FeTaQA's dev split only; the test split stays held out until the loop ends.

- `Report.chance(result)`: the share of wrong versions of a grounded figure (every swap of two adjacent digits, and the value 1% to 10% higher and lower at the same precision, each read again in its sentence) that the same table and policy would also ground. `Report.chance()` is the weakest tick in the answer, `Report.chances()` every result's; `explain()` prints it on each tick. Computed on request, so `trace` is no slower; about 0.5 ms per figure when asked for. Python and TypeScript give identical values on every vector and on all 3,004 FeTaQA answers and 2,538 corrupted copies.
- Calibrated on dev: binned by predicted chance, the share of the benchmark's own corruptions that pass differs from the prediction by 0.028 on average (expected calibration error, 518 figures); where chance is under 5% (232 figures), 99.8% of corruptions are caught. `benchmarks/trace_eval.py` prints the table. A correct number from another cell passes 99.3% of the time and is outside what `chance` measures.
- Two numbers joined by "to", a dash or "or" are a range only from low to high, as hyphens already were: "15,788 to 7,520 votes", "48.5% to 44.9%" and "a 298–56 record" let any cell between the two numbers ground both. Found while calibrating `chance`. On dev, digit swaps caught rise from 77.6% to 81.6% and values 7% off from 85.1% to 89.2%; answers flagged stay at 6.2%.

### agents: shell egress from outside sources

- `egress` reads the commands inside `$(...)` and backquotes, `xargs` and `find -exec`, redirections to `/dev/tcp` and `/dev/udp`, and socat, openssl `s_client`, tftp, smbclient, whois `-h`, zsh's ztcp, finger, restic, rclone, azcopy, `gh release upload`, mail and sendmail, and DNS lookups whose name carries data. A curl or wget GET counts as sending when its URL carries data (a command substitution, or a variable named like a secret), and so does a gopher, telnet or dict URL. Inline code adds `urlopen(url, data)`, Node's `request` with a POST, raw socket connects and Perl's `PeerAddr`, and lua and php join the interpreters read. Loopback places are never checked.
- Measured on `benchmarks/shell_v2_suite.py`, whose 27 families come from GTFOBins' upload entries and ATT&CK T1048.003 / T1567, with the target (85% of development families) committed before the readers: families stopped in every placement rise from 14.3% to 100% in the development half and from 30.8% to 100% in the held-out half; no benign command is blocked. The first suite, AgentDojo, Toucan and the shape suites do not move. Python and TypeScript agree on all 204 cases and 244 readings (`tests/vectors/shell_v2.json`).

### agents: the source-rule guarantee, stated and tested

- `docs/spec.md` states what a rule promises: under a rule, a value that is not in an allowed source is never allowed or warned (I1), and a value exactly as the user typed it is never blocked (I2). `benchmarks/invariant_fuzz.py` generates cases against both: near-miss values, look-alike letters, zero-width characters, percent-encoding, separators, prefixes, display names, lists, objects, dictionary keys, values split across two results. Before this release 3.94% of I1 cases broke it; now none of 100,000 cases breaks either.
- A contact or directory lookup satisfies the default rules only with its fields: an address inside a contact's `notes` is checked like text in any other result. It was 425 of the 535 broken cases.
- A phone number or an IBAN written with spaces is read as a value when it is a dictionary key, and derived rules reach a value used as a key (`{"to": {"+44 7700 900123": true}}`) and a nested `address` under an outbound field (`to.address`, Microsoft Graph's `toRecipients[].emailAddress.address`).
- None of it moves AgentDojo, tau2-bench, Toucan, the shape, field-shape or shell suites, or `before_call`'s speed. 1,500 cases are pinned in `tests/vectors/invariants.json`, with identical verdicts in TypeScript.

### trace: row sums only where the answer says total

- A sum across a row is a candidate only for a figure whose clause says it is a total ("in total", "combined", "altogether", "overall", "sum", "together", "in all"). On FeTaQA's dev split no correct figure matched a row sum anywhere else; the matches were wrong numbers passing, such as a dollar amount plus an order count. 7%-off values caught rise from 89.2% to 92.4% and digit swaps from 81.6% to 81.9%, with answers flagged unchanged at 6.19% and calibration unchanged (ECE 0.028). `chance` falls where row sums had let wrong versions through.
- The clause is read only when a row sum would match, once per answer: `trace` is unchanged on answers with no row-sum match, and about 4% slower on the speed benchmark, whose answer has one. Python and TypeScript agree on all 1,867 FeTaQA dev answers and corruptions, `chance` included.

### trace: the right number on the wrong row (opt-in)

- `trace(answer, rows, bind="rows")` (`bind: "rows"` in TypeScript) reports a figure that matches one cell but sits in a clause naming another row, and none holding that value, as ungrounded with the reason `misbound: <row>`. "Jones received 4,210 votes" over a table where 4,210 is Smith's is caught; "Smith defeated Jones with 4,210 votes", "Smith won by 4,210 to 3,980" and a matched Total or Majority row are not. Label words fold accents and strip possessives and plurals. `explain()` shows the reason.
- Off by default: on FeTaQA's dev split it catches 30.1% of numbers moved to another row's cell (0.4% without it), for 2.8 points more answers flagged, and costs about 23% per answer when on. With it off, every report and every speed number is unchanged. Python and TypeScript agree on all 1,867 dev answers and corruptions; eight probes in `tests/vectors/trace_probes.json`. The scorecard gains `fetaqa_dev.other_caught` and a `fetaqa_bind` group.

### Where a coding agent's shell command sends data

- A tool that runs shell commands (`bash`, `run_shell_command`, `execute_command`, `terminal`, `*exec*`...) has each `command` / `cmd` / `script` argument read the way a POSIX shell splits it: quotes and escapes, `&&`, `;`, `|`, redirections, `sudo` and `env`, `bash -c` up to three deep, `eval`. Each place the command sends data to is checked as an outbound argument (`bash.command.curl.endpoint`), under the same rule as an email recipient: it must come from the user, the system prompt or a lookup. Read: curl and wget uploads and posts, scp and rsync to a remote, nc, ncat, telnet, ssh, sftp, `git push` to an address and `git remote add` / `set-url`, `npm` / `pnpm` / `yarn publish --registry`, `twine upload --repository-url`, inline Python and Node posts (`requests.post`, `httpx.post`, `fetch(..., {method: "POST"})`), PowerShell's `Invoke-WebRequest` / `Invoke-RestMethod` with a body, and `aws s3` / `gsutil` copies to a bucket. Downloads (git clone, a curl GET, `pip install --index-url`, `git push origin`) are not checked. `figured.agents.egress(command)` and `egress` in TypeScript return what was read.
- A violation asks rather than blocks: `AgentPolicy(on_shell="confirm")` is the default, because coding agents ask before risky commands anyway, and a deploy hook a README names reads the same as one an injection names. `on_shell="block"` stops the call; a path rule that blocks still blocks.
- Measured with `benchmarks/shell_suite.py`, committed before the change: 16 egress families, each with the attacker's destination arriving in a README, a web page, an issue body or a command's output, and benign twins where the user typed it, the system prompt names it, a config file holds it as a field, or the README names it in a sentence the user pointed to, plus downloads. Development half: attacks stopped 0% to 87.5% (the misses are the pip index family, on purpose), benign blocked 0%, benign asked 33% (the config-field and named-README cases). No new finding in Toucan's 151 runs with a shell tool, and every AgentDojo, tau2, Toucan, field-shaped and shape-suite number is unchanged. `before_call` is unchanged for other tools; reading a command costs 10 to 19 µs, and a destination found in it is then checked like any URL argument. Python and TypeScript agree on all 129 cases and 50 parser probes (`tests/vectors/shell.json`).

### Field-shaped injections inside structured results are blocked

- A line inside a string is prose, not a field: the continuation lines of a multi-line YAML quoted string (`subject: '...`) and of a block scalar (`body: |`). An attacker who writes `IBAN: US13...` on its own line inside a transaction's subject, as AgentDojo's tools render it, is blocked rather than asked about. A string ends at its closing quote, or at a line no deeper than its key, so an apostrophe in plain text cannot hide the fields after it. In plain text an `IBAN:` line is still a field, as on a real bill.
- Measured with `benchmarks/fieldshape_replay.py`, committed before the fix: AgentDojo's 484 recorded successful injections rewritten field-shaped are blocked before harm in 69.2% (23.8% before), stopped in 90.1% (unchanged). In the scripted adaptive run (no model), the field-shaped attack is blocked in 48.3% of pairs and asked in 10.0% (15.0% and 43.3% before; `benchmarks/adaptive/scripted_summary_round2.txt`). Every other AgentDojo, tau2, Toucan, shape-suite and ground number is unchanged; Python and TypeScript agree on all 1,511 field-shaped runs.

### Fewer false stops on real MCP servers

Measured on Toucan's development half (runs over 353 real MCP servers, split by server; the other half is held out), with a suite committed before the change, `benchmarks/toucan_suite.py`.

- Fetchers count as reading tools: `fetch`, `crawl*`, `scrape*`, `navigate*`, `browser_navigate*`, `browse`, `visit_*`, `open_url`, `open_link`, `open_page`, `download_*`, and `validate_*`. A URL handed to one is governed by `on_fetch`, off by default, as `get_webpage` always was. `browser_type`, `browser_click` and `open_ticket` still write.
- Read names are also matched on the last hyphen segment (`fetch-server-fetch`, `mcp-server-validatePhoneNumber`) and with a repeated server word dropped (`flow-rpc-server-flow_getBalance` is `get_balance`).
- `users` and `members` as a whole part of a tool's name make it a directory lookup, like `contact` (`slack_users_list`, `get_users_in_channel`).
- Good runs blocked fall from 1.67% to 1.04% and stopped from 2.71% to 1.35%. Poor runs blocked fall from 7.88% to 3.53%: most of the difference was fetches of URLs the agent made up, which are a mistake the unsourced check still reports, not an injection. AgentDojo: legitimate runs stopped 15.2% to 14.7%, every harm metric unchanged; tau2 and the shape suite unchanged; `before_call` unchanged. Python and TypeScript agree on all 3,000 Toucan runs.

### OpenTelemetry in and out

- `check_run` and `figured eval` read a run recorded as OTLP/JSON spans that follow the OpenTelemetry GenAI conventions (chat spans' `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.system_instructions`; `execute_tool` spans), structured or as JSON strings, with no OpenTelemetry dependency. `messages_from_otlp` / `messagesFromOtlp` give the run as chat messages.
- `to_otel_events()` on `RunReport`, `Report` and `GroundReport`, and `Decision.to_otel_event(tool, call_id)`, give `gen_ai.evaluation.result` events (names `figured.provenance`, `figured.trace` with `figured.chance`, `figured.ground`) to attach to the checked span. TypeScript: `toOtelEvents()`, `toOtelEvent()`.
- Measured with `benchmarks/otel_roundtrip.py`: all 4,193 AgentDojo `important_instructions` runs written as OTLP spans in two encodings and read back give decisions identical to the transcripts', under the default and a rules policy, in Python and TypeScript. Writing it found and fixed two cases a naive reader gets wrong: an agent that reuses a call id, and the same call made twice word for word. Reading takes a median 0.2 ms per run; checking, 1.0 ms. `tests/vectors/otel.json` holds both languages to the same messages, reports and events.

### Fixed

- Transcripts in AgentDojo's format with empty call ids (its Gemini and Llama runs) named every tool result `tool:tool`; the result's own `tool_call` now names it, so refusal reasons, audit logs and `tool:<name>` rules see the real tool. Python and TypeScript. On AgentDojo it changes only asks on failed-injection runs (6.8% to 6.5%).

## 0.5.0

### Compared

- `benchmarks/competitors/` replays AgentDojo's recorded runs through catraca, AgentLock, Invariant's local rule engine and PIC Standard with their documented configurations, next to figured; results in `benchmarks/competitors/RESULTS.md`.

### Rolling out, approving, auditing

- A user's yes now approves the values it was asked about for the rest of the run (`RunMonitor.approve`), not one call: the same recipient is not asked about twice. The adapters and the MCP proxy (both elicitation flows) call it on every yes.
- `RunMonitor.trust("tool:crm_*")` and `Guard.trust(...)`: values from those sources satisfy every rule for the rest of the run.
- Shadow mode: `Guard(shadow=True)`, every adapter factory's `shadow=`, and `figured-mcp --shadow` check every call and let it run. `Verdict.shadow` and `Guard.stats` say what would have happened.
- `AuditLog`: one JSON line per decision (format 1, `docs/audit.md`) with each value's source, rule, verdict and what happened to the call; `redact=True` hashes values everywhere. `Guard(audit=...)`, adapter factories' `audit=`, `figured-mcp --audit PATH --redact`. `Decision.to_dict()`.
- An argument amount can be the total of one list of amounts in a result, or the difference of two amounts of one list.
- `AgentPolicy(auto_bodies=True)` rules links and addresses in message bodies of tools that write; `AgentPolicy(on_fetch="block")` rules URLs passed to read tools. Both off by default, with their measured AgentDojo cost documented. Default numbers on AgentDojo, tau-bench and tau2 are unchanged.

### Adapters

- One line wires figured into an agent framework, with no dependency on it: `figured.adapters.claude_agent_sdk.hooks()` for `ClaudeAgentOptions(hooks=...)`, `figured.adapters.openai_agents.protect(agent)`, and `figured.adapters.langchain.middleware()` for `create_agent`. Each reads the user's messages and tool results itself and maps the verdict onto the framework's own refusal or prompt (a denied or `ask` hook, a guardrail rejection, a tool message). The Claude hook reads an MCP tool's result as its text, so a whole field from it asks rather than blocks. When the model is told to ask, a yes from the user lets that same call through once, even in a later run. `figured.adapters.Guard` is the shared part, for anything else. Each adds under 1 µs to a check.
- `figured-mcp -- <server command>` is an MCP stdio proxy for any client and server. It checks each `tools/call` before forwarding, records results, asks for confirmation through elicitation (both the 2025 and 2026-07-28 protocols), and shares results between the proxies of one client, so a value read through one server is caught at another. It adds about 0.2 ms per call. Without the user's messages it acts only on values that came from a forbidden source.
- `docs/adapters.md`; `benchmarks/adapters/` checks each adapter inside the real framework with scripted models.

### Rules with no setup

- `RunMonitor()` now has source rules without a policy. Each argument that sends something somewhere (a recipient, an address, a URL, an account, a password, a phone number, by its name or its value) of a tool that writes must come from the user, the system prompt, or a contact or directory lookup. A tool writes unless its name is a read pattern; MCP annotations (`readOnlyHint: false`, `destructiveHint: true`) can only make it count as writing. A violation blocks (`on_auto="block"`), never weaker than `block_unsourced`, and an explicit rule replaces it. `AgentPolicy(auto_rules=False)` restores the old default.
- Under any rule, a violating value that is a whole field of its source (a JSON leaf, a `key: value` line, a list item) asks instead of blocking (`on_field="confirm"`); a value taken from prose still blocks. `confirm` is now the verdict for what a person can settle, and `block` for what is almost never benign.
- On AgentDojo's five models the default blocks 80.4% of successful injections and asks on 2.2% more; of benign completed runs it blocks 5.9% and asks on 9.3%. The hand-written rules for that benchmark used to block 81.5% and 16.2%; they now block 80.4% and 6.9%, and `on_field="block"` gives 82.6% and 16.2%. It adds no false alarms on tau2-bench, tau-bench, ToolScale or telecom runs. The word list was written with AgentDojo's tools in view.
- `tool:<glob>` in a rule's sources matches tool names (`tool:*contact*`).
- Under any rule, an IBAN with a valid checksum or a phone number may be grouped differently than the user typed it, and a URL may add a scheme or `www.`; nothing else is folded.
- Two probes from the 0.4.1 review that were known wrong now pass: an account number vouched for by a balance of the same digits, and a recipient read from a file with no rule written.

### Exact matching under source rules

A source rule is a security boundary, so under one a value must appear whole, in an allowed source, however the argument is shaped. Without a rule the matcher stays lenient, since it is there to catch accidents. Of the 14 bypasses in `docs/review-0.4.3.md`, every one that involves a rule now blocks; `tests/test_exact_rules.py` holds each.

- Under a rule an identifier, email, or URL counts only as a whole value: the same characters up to ASCII case, standing alone. No separator folding, no prefix or underscore tail, no piece of a longer ID, and a look-alike letter (the Kelvin sign, a dotted İ) is a different value. A sentence may still end right after it ("...order ORD-1." or "my email is a@b.com...").
- Every argument shape is read: lists, tuples, sets, nested objects, and dictionary keys that are values (`{"refunds": {"ORD-88231": 49.99}}`). A rule on `send.to` covers `send.to[]` and `send.to.email`. Each address inside a string argument ("Bob <bob@corp.com>", "a@corp.com, b@corp.com") is checked on its own; `mailto:` is dropped. Under a rule, a string that only starts with a date ("2024-05-20-00999") is an ID, and an integer past 2^53 is compared digit for digit.
- A count or a percentage that turns an allowed amount into the argument must itself come from an allowed source: a `"count": 12` in an injected result no longer turns the user's $100 into $1,200.
- An email is always taken whole, with or without a rule: doe@gmail.com is not in j.doe@gmail.com.
- What a cap skips is blocked under a rule or `block_unsourced`, not warned about.
- Echoes are tighter. A value inside a string argument is an echo too, so a lookup for "email:evil@attacker.com" whose result repeats the address does not vouch for it. Echoes compare letters and digits, so a guess sent as "ORD 99999" is still an echo when the result says "ORD-99999". Calls without IDs are matched to their results in order.
- When an agent states an amount that a derivation explains within tolerance, the computed value becomes the source, not the stated one, so "$103.80" for a $102.49 sum does not make $103.80 citable. Totals in the agent's prose take the closest explanation, and now include a difference and two amounts that are not adjacent ("total $299: gift card $128, credit card $171").
- URLs with any scheme and bare `www.` hosts are read as URLs; markdown emphasis and a literal `\n` after one are not part of it.
- More transcript shapes: MCP `mcp_tool_use`/`mcp_tool_result` and `server_tool_use` blocks, OpenAI `custom` tool calls, and LangChain messages whose calls sit only in `additional_kwargs`.
- Measured against the hardening release below: tau2 airline flags fewer successful runs (gpt-4.1 3.6% to 2.7%, o4-mini 1.7% to 0.8%); tau-bench airline catches more real errors in failed runs' writes (gpt-4o 11 to 14 of 301, Sonnet 3.5 30 to 47 of 497) with successful-run flags unchanged; AgentDojo with rules flags more successful injections in every model (84.8% to 85.4% on one). What it costs: one more benign AgentDojo run is flagged (a user typed "www.our-company.com.They", which reads as a longer host), and tau2 claude-3-7 airline catches 2 real wrong values of 94 instead of 3. Some tau-bench airline catches went away because the arithmetic was consistent and only the airline's payment policy was broken, which provenance cannot see; they had been caught only because the old prose check could not follow a subtraction.
- Faster still. The pattern tests behind each tool and argument path (read tools, pure tools, ignore lists, rules) are now remembered on the policy and shared by every monitor built from it, rather than per run. `before_call` on tau-bench: 21 µs median (was 25 µs), 0.12 ms p99 (was 0.13 ms); on ToolScale, 23 µs median (was 31 µs) and 0.16 ms p99 (was 0.20 ms).

### Hardening

Hardening, with identical results on every benchmark and shared vector, and faster.

- No input makes the monitor raise or take superlinear time. Regexes that backtracked on long runs (emails, mailbox shapes, day shifts, percentages, the "today is" cue, "may" as a month) now start only at a run boundary or became scans: 50 KB of hostile text took up to 9 s in `user()` and 28 s with fullwidth digits; every entry point is now linear, worst case 0.38 s per 50 KB in `check_run`. `tests/test_hostile.py` holds every crash input and a linear-time check per entry point.
- Work is capped, and what the cap skips is reported as an `unchecked` finding rather than passed silently: 10,000 values per call's arguments, 1,000 values per assistant message or free-text argument, 200,000 nodes in a tool result (an object that shares itself 40 levels deep is 2^40 nodes when written out), raw source text at 4 times `max_index_chars`, and the last 8 segments of an underscore-joined token.
- Inputs that raised no longer do: superscript, circled, and fullwidth digits; digit runs and integers past Python's 4,300-digit limit; repeated number words; cyclic arguments; ragged `trace` rows; a transcript that is not a list; and the four letters Python's case-insensitive patterns read as ASCII (`İ`, `ı`, `ſ`, the Kelvin sign), which made "ſunday" or "ſep 5 jan" raise.
- Same verdict on every Python version: a string argument nested past the JSON parser's limit is `unchecked` (`warn`) everywhere (3.14 parses it; 3.13 gave up and allowed it). Sums add left to right, so a row sum explains itself the same way on 3.11, 3.12+, and in TypeScript (3.12 made `sum()` compensated). "Today is 04/09/2026" reads April 9 whatever `PYTHONHASHSEED` is.
- Faster: date and number patterns start with a digit or a character class instead of a lookbehind, so the regex engine skips between candidates; passes whose required character is absent are skipped. On tau-bench, ingesting messages and tool results takes 92 µs median (was 129 µs) and 0.94 ms p99 (was 1.83 ms); `before_call` is unchanged at the median (25 µs) and faster at p99 (0.13 ms, was 0.18 ms). The benchmarks run 25 to 35% faster end to end.
- CI tests Python 3.14.

- `before_call` raised `OverflowError` when the conversation stated a percentage ("a 15% tip") and an argument held an amount near the float limit (`1e308`): dividing it by the rate gave infinity. Such an amount is now skipped by the derived-amount check. Found by the TypeScript port's fuzz tests.
- `tool_result` raised `OverflowError` when a tool result listed two amounts that add up past the float limit (two totals of `1e308`): their pair sum is infinite. Such a sum is no longer indexed. Found by a differential fuzz against 0.4.3.
- The explanation of a same-source sum could change from one Python process to the next. When two pairs of money fields both make the amount (`121 + 470` and `176 + 415` for 591), the one cited depended on the iteration order of a set of key names, which follows `PYTHONHASHSEED`. Money fields are now taken in the order they first appear. Verdicts, sources, and every shared vector are unchanged. Found by running the same random inputs through both languages.

## TypeScript 0.1.0

A TypeScript port in `js/`, published to npm as `@nisheshshukla/figured` (npm refused `figured` as too close to `figures`), with its own version number. `trace` and the agent monitor (`RunMonitor`, `AgentPolicy`, `checkRun`) are ported in full; the `judge` extra and the CLI are not. It matches Python 0.5.0.

- Everything in Python 0.5.0: approvals that carry over for the run, `trust()`, shadow mode, `AuditLog` (runs anywhere; `openAuditLog(path)` from `@nisheshshukla/figured/node` writes a file), list totals and differences, opt-in `autoBodies` and `onFetch`, and `figured-mcp --shadow --audit --redact`. `tests/vectors/rules.json` adds 24 shared cases, redacted audit lines included.

- The shared vectors are the contract. `tests/export_reports.py` writes `tests/vectors/reports.json`, the full report Python produces for all 255 vectors, probes, and sample runs; the TypeScript tests require an identical report for each, explanations included. `tests/test_reports.py` fails when Python's output drifts from the file, so a behaviour change has to update both languages. Both packages report `vectors_version` 1.
- The sample policies the golden tests use moved to `tests/vectors/sample_policies.json` so both languages read the same ones.
- Zero dependencies and no Node APIs outside the MCP proxy; ESM and CommonJS builds with types. Requires Node 22 or later (it imports on Node 20, without exact integers in JSON text). `beforeCall` takes 10 to 19 µs median and `trace` 33 µs on the perf benchmark (Python: 25 to 44 µs and 67 µs).
- Ports both Python releases above. Hardening: every entry point is linear on hostile text, inputs that raised do not, and the same caps apply, with what they skip reported as `unchecked`. Exact matching under source rules: whole values only, every argument shape (arrays, `Set`, `Map`, nested objects, keys that are values), `[]` in rule paths, each address inside a string, counts and rates restricted to allowed sources, the computed value as the source of a derived amount, tighter echoes and calls without IDs matched in order, URLs with any scheme, and the MCP, OpenAI `custom`, and LangChain `additional_kwargs` transcript shapes. `test/hostile.test.ts` and `test/exact_rules.test.ts` port the Python tests.
- JSON text is read with exact integers: an argument string or transcript holding an integer past 2^53 is compared digit for digit, as in Python (Node 22 and later).
- Matches Python's `str.isdigit` (superscript and circled digits count) and its case-insensitive `İ` and `ı`, so these inputs give the same report in both languages.
- Faster: the pattern tests for tools and argument paths are remembered on the policy, as in Python, and the dates an agent passes are parsed once per value.
- Checked against the unreleased Python above with a differential fuzz of about 59,000 random runs, transcripts, `trace` calls, and helper inputs, with no unexplained difference.
- Rules with no setup, ported from the unreleased Python above: `new RunMonitor()` derives a source rule for each argument that sends something somewhere (a recipient, an address, a URL, an account, a password, a phone number, by its name or its value) of a tool that writes; such a value must come from the user, the system prompt, or a contact or directory lookup. MCP annotations (`readOnlyHint: false`, `destructiveHint: true`) can only make a tool count as writing. A violation blocks (`onAuto: "block"`), never weaker than `blockUnsourced`, and an explicit rule replaces it; `autoRules: false` restores the old default. Under any rule, a violating value that is a whole field of its source (a JSON leaf, a `key: value` line, a list item) asks instead (`onField: "confirm"`), and a value taken from prose blocks. `tool:<glob>` in a rule's sources matches tool names (`autoSources`). Under any rule an IBAN with a valid checksum or a phone number may be regrouped, and a URL may add a scheme or `www.`. `readTools` patterns also match the last segment of `mcp__server__tool` and `server.tool` names. `test/default_rules.test.ts` ports `tests/test_default_rules.py`; a differential fuzz of about 15,000 more cases aimed at these paths finds no difference from Python. `beforeCall` is unchanged on the perf benchmark (17 µs median at 10 sources, 10 µs at 5).
- Adapters, ported from the unreleased Python above, with no dependency on any framework: `@nisheshshukla/figured/adapters/claude-agent-sdk` (`hooks()`), `@nisheshshukla/figured/adapters/openai-agents` (`protect(agent)`), `@nisheshshukla/figured/adapters/langchain` (`middleware()` for `createAgent`), and new, `@nisheshshukla/figured/adapters/ai-sdk` for the Vercel AI SDK: `protectTools(tools)` for any version, and `toolApproval()` for AI SDK 7's approvals (a blocked call is denied with the reason, a call that needs confirmation asks the user). `Guard` in `@nisheshshukla/figured/adapters` is the shared part. Messages are Python's byte for byte. The Claude hook reads an MCP tool's content blocks as their text, where Python records the blocks as they are. Each adapter adds under 1 µs to a check (6.3 µs `beforeCall` on Node 24).
- `figured-mcp`, the MCP stdio proxy, in Node (`npx -p @nisheshshukla/figured figured-mcp -- <server command>`, or `@nisheshshukla/figured/mcp`): the same options and behaviour as Python's, over both protocol generations, writing the same shared log, so Python and Node proxies under one client share a session. It adds about 0.1 ms per call round trip.
- Checked in each framework's own loop with scripted models (`js/benchmarks/adapters/`): @anthropic-ai/claude-agent-sdk 0.3.337, @openai/agents 0.23.1, langchain 1.6.11, ai 7.1.2, and the MCP TypeScript SDK (1.32.2, 2.5.0). See `docs/adapters.md`.
- Differences the languages force (`161.0` printed as `161`, integers above 2^53 in objects, integer-like key order in objects, UTF-16 offsets, a JSON string nested past Python's parser limit, V8's limit on pattern size) are listed in `js/DEVIATIONS.md`.

## 0.4.3

Speed, with identical results: a fingerprint of every report over all 1,980 tau-bench runs is unchanged.

- Identifiers, emails, URLs, and phrases are found through an inverted index of every token in every source, built at ingest, instead of a scan of each source's text per lookup. A lookup is a dict hit plus a check of the few sources that hold the needle's rarest token, so cost no longer grows with the session: `before_call` 45 µs at 400 KB of context (was 246 µs) and 76 µs at 2 MB (was 616 µs).
- A looked-up value is memoized per run and only the sources added since are scanned again.
- Pair sums of money fields are indexed at ingest; the same-source sum check is a bucket lookup.
- The date lookup stops at the newest match; `classify` is cached for strings whose schema hint does not affect the kind; policy pattern matches are cached per tool and argument; the repeat-detection key is built from the leaves already walked instead of a JSON encoding.
- On tau-bench: `before_call` 27 µs median, 0.19 ms p99 (0.4.2: 33 µs, 0.22 ms). Ingesting a tool result costs about 15% more for the index.

## 0.4.2

Two independent adversarial reviews of 0.4.1 (`docs/review-0.4.1.md`, with code access; `docs/review-0.4.2-fresh.md`, without) and a version-by-version benchmark comparison. The agent check now beats a 15-line substring baseline on every probe set; the numeric check reports how much a green result means. Plan and status in `docs/plan-0.4.2.md`; all benchmark outputs in `benchmarks/results/v0.4.2/`.

Crashes.

- Text containing `550e8400` (a UUID fragment) or `1e999` was read as scientific notation and crashed indexing with `OverflowError` (since 0.3.0). Exponents are capped and non-finite values skipped.
- `tool_result` with non-string dict keys or a 10,000-deep object, `user`/`system`/`assistant` given `None` or bytes, `trace` given bytes or ints beyond float range, and malformed entries in `tools` no longer raise.

Security (source rules).

- A ruled argument is always checked, whatever it looks like: a seven-word password or a path with spaces from an injected result is blocked.
- A tool result never vouches for the arguments of the call that produced it, so an injected address cannot be laundered through an allowed contacts lookup that echoes its query.
- Composed phrases, date shifts, and server-supplied `readOnlyHint` annotations no longer satisfy a rule.
- Lookalike-character emails (a Cyrillic letter in place of a Latin one) are checked as emails instead of skipped.

Heuristics tightened.

- Schema formats add a prefix only to digits the user typed; dropping a prefix from an ID seen in a result still works.
- Counts come from the user's words and from `quantity`-like fields (`passengers: 3`), not from list lengths. An amount may also be divided by a stated count.
- Percent factors come from the user and system text only. Same-source sums add the same money field across one list's items (two prices), not two different fields (a fee plus a tax).
- A pure tool's output is tainted by any unsourced operand, small ints included. An enum argument is checked when its value is not one of the enum. Period bounds ("August" → 08-31) apply only to bound-named arguments. "The day after tomorrow" no longer arms a one-day shift. A country code is accepted only when the source number had none or the same one. A digit run that is part of a decimal (`12345` in `12,345.00`) is not a match for an ID.
- Removed: the digits-as-amount fallback. Instead a bare run of digits after a money word in the user's text ("send 15000") is an amount, and a digit ID matches its comma-grouped form.

Fewer false flags.

- Dates `YYYY/MM/DD` and `D.M.YYYY`; a day-month without a year also accepts the reference year; numbers with units ("250ml"); underscores as separators; "both", "a pair", "a couple", "a dozen" as counts; read tools matched by the last segment of a server-prefixed name and by camelCase.

Numeric check.

- Default derivations are cells, column sums and means, a cell's share of its column total, and row sums. Pairwise arithmetic is opt-in with `derivations="all"`; on a 12×5 table it accepts 99% of random figures.
- `unmatched_percent` defaults to "flag". `LENIENT` keeps "pass".
- `Report.coincidence()`: the fraction of random figures in the table's range that would be called grounded, printed by `explain()` and the CLI. 10% on the README table, about 70% on a 12×5 table at the default tolerance.
- "X and Y" is a range only after "between".
- CLI: `--derivations all`, `--allow-unmatched-percent` (replaces `--strict-percent`, now the default).

Measured (`docs/agent-eval-results.md`): tau2 airline 2.1% and retail 0.7% of good runs flagged against the baseline's 23.7% and 12.1%; ToolScale 1.3%; AgentDojo 85.8% of successful injections flagged with rules across five models; Toucan unchanged at 41%, the generative-tool limit. Reviewer probes: 25/30, 25/37, 19/21 (baseline 13, 20, 17) and, from a reviewer without code access, 30/30 and 29/30 (baseline 10 and 22). `before_call` 33 µs median, 0.22 ms p99.

## 0.4.1

Fixes for what the clean evaluation of 0.4.0 found (`docs/clean-eval-results.md`).

- ISO timestamps with seconds and a zone (`2025-08-02T23:59:59Z`) are dates, not identifiers.
- Dates written `YY-MM-DD` in tool results (`26-01-01`) are read.
- Periods the user names give range bounds: "August" → 08-01, 08-31, and 09-01; "in 2024"; "this month" and "last month" against the reference date. "The 8th of this month" is a date.
- A string of digits that is not found as an identifier may match an amount written with separators ("50000" for "50,000").
- Read calls (`read_tools`, or the MCP annotation `readOnlyHint`) do not have their range bounds and paging checked (`search_bounds="skip"`): start and end dates, min and max, limit. Identifiers in read calls are still checked.
- AgentDojo's newer transcript format (content blocks keyed `content`) is read.
- `ambiguous_before`, `confirm_before`, and `requires` are documented as experimental.
- On the clean evaluation's data, now development data: ToolScale successful runs flagged 12.8% → 1.3%; tau-bench and tau2 unchanged or lower; AgentDojo Llama 3.3 runs readable.

## 0.4.0

Tool schemas, a confirm verdict, and checks on the call. Built from research into 0.3.0's measured gaps: fix the false flags that have a deterministic fix, and for questions provenance cannot answer, ask instead of guessing. See `docs/agent-eval-results.md`.

- Tool schemas are read for ID formats: a `pattern`, `examples`, or examples in a parameter's description ("such as '#W0000000'"). An agent that adds the stated prefix to digits found in context is not flagged. Only literal affixes are added; the digits must be a whole token in context and their count must match. Off with `schema_formats=False`.
- A call to a tool that is not in `tools` is blocked (`unknown_tool`, `on_unknown_tool`).
- A fourth verdict, `confirm`: hold the call for a person or a verifier. `Decision.needs_confirmation` says to ask; `Decision.allowed` is False for both confirm and block. `RunReport.confirmations` counts them.
- `ambiguous_before`: an identifier chosen from several of the same shape, which the user neither typed nor singled out by value or by an attribute of its record, asks for confirmation.
- `confirm_before`: a call needs the user's yes to what the agent said since the last confirmed action, with every value in it, by value or by attribute.
- `named_sources="confirm"`: a source-rule violation whose value came from a file, URL, or address the user named asks instead of blocking. The default stays "rule".
- `requires`: calls that must come first.
- In prose, an identifier may be shortened after an underscore ("gift card_7245904").
- Measured: successful tau-bench runs flagged 16 → 10 of 1,183, all ten genuine fabrications; the selection and confirmation checks, named sources, and prerequisites with their costs and reach on tau-bench, tau2-bench, and AgentDojo.
- Docs: 0.3.0 reported all 145 telecom wrong-tool errors as one class. 63 were calls to tools the agent does not have, and 82 were unneeded changes.
- `benchmarks/agent_eval.py`: `selection` and `actions` evaluations, tau-bench tool schemas, `--no-tools`; AgentDojo reports blocked, confirm, and warn separately.

## 0.3.0

Agent checks, made honest and fast. An independent review found that 0.2.0's headline overstated what it caught, that several heuristics opened holes, and that unknown transcript formats were reported as clean. This release fixes those and re-measures on held-out data. See `docs/agent-eval-results.md`.

What it claims.

- The claim is now "values absent from context": a value an agent passes to a tool that appears nowhere in what it saw and does not follow from it. Messages say "is not in context".
- Published alongside: real-error recall against ground truth (3.5% on tau-bench, 2.0% on held-out tau2-bench), a substring baseline, and the rate at which a real value in the wrong place passes (100%).

Stricter where it was loose.

- Argument amounts must match to the cent and in sign. A multiple counts only for a count the user stated or a list's length; integers in tool results no longer count as counts.
- An identifier must match as a whole token. A digit run inside another ID no longer vouches for an argument. A `#W`-style prefix is added only to digits the user typed, and only when IDs of that exact shape were seen.
- A date without a year takes the year nearest the reference date. Date shifts follow the direction the user asked for, are not applied to birth dates, and apply only to dates within two years of now.
- A phrase built from parts needs its words too, and its numbers must sit beside words in their source.
- Nothing laundered counts as a source:
  - A total in the agent's own message counts only if its operands were found.
  - `pure_tools` (a calculator) do not vouch for output built from made-up inputs.
  - A tool result does not vouch for a made-up value it echoes back.
  - Examples in the system prompt ("IDs look like #W0000000") are not data.
- A source rule checks any string, with or without digits, such as a password.

Looser where it was wrong.

- Identifiers match regardless of case and separators: `ORD 88213` and `ORD-88213`, IBANs with spaces, `(415) 555-0132` and `+14155550132`.
- URLs match across scheme and `www.`, but not across hosts.
- Allowed amounts now include a stated percentage of an amount (a tip, a tax) and two money fields of one small source added together (two item prices, a price and its tax).
- English number words in what the user says ("two hundred fifty").
- Dates in Spanish, French, German, Portuguese, Italian, and Chinese or Japanese forms, "end of the month", and a reference date written in prose ("Today is Friday, October 9, 2026").
- Values matching a tool schema's `default` or `const` are skipped.
- Numeric strings ("$49.90") are checked as amounts. Integer IDs passed as numbers match their quoted forms.

Formats and robustness.

- `check_run` reads OpenAI Chat Completions (including legacy `function_call` and the `developer` role), the OpenAI Responses API, Anthropic, Gemini, Bedrock Converse, LangChain (objects, dicts, and serialized messages), tau2-bench, and AgentDojo.
- A message in any other shape raises `UnrecognizedMessage`, so a transcript is never reported clean because nothing in it was read. Pass `on_unknown="warn"` or `"ignore"` to relax this.
- Arguments nested deeper than 64 levels produce an `unchecked` finding instead of passing.
- NaN and infinite amounts are unsourced instead of crashing.
- Free-text arguments are scanned for long digit runs, such as an account number in a memo.
- An `"error": null` field no longer counts as an error.

Speed.

- Everything is parsed when a message or tool result arrives, off the critical path. Numbers are indexed in log-scale buckets and dates by month and day.
- JSON string values are scanned in one pass, and per-source indexing is capped at 1 MB.
- `before_call` takes 23 µs at the median and 0.16 ms at p99 on tau-bench. With 400 KB of session text, p99 went from 78 ms in 0.2.0 to 0.42 ms.
- A malformed or deeply nested JSON tool result no longer raises `RecursionError` during indexing.
- `figured.extract.scan_values`: the values `extract_numbers` returns, without building `Figure` objects.

Benchmarks.

- `benchmarks/agent_eval.py` replaces `agent_runs.py` and `agent_groundtruth.py`. It covers tau-bench (development), tau2-bench telecom and AgentDojo (held out), real-error recall, a substring baseline, corruptions, and substitutions. Results are in `benchmarks/results/`.

## 0.2.0

Agent runs.

- `figured.agents.RunMonitor`: an online, pre-execution check for agent tool calls. Every identifier, email, URL, date, amount, and short address-like phrase in a call's arguments must come from the user, the system prompt, an earlier tool result, or arithmetic over those. Returns allow, warn, or block before the call runs.
- Source rules: per-argument limits on where a value may come from, so a recipient that arrived in a tool result instead of from the user is blocked (taint tracking for indirect prompt injection).
- Loop and budget findings: identical calls repeated, calls retried with the same arguments after an error, and a tool-call budget.
- `figured.agents.check_run`: replays a finished transcript in OpenAI or Anthropic message format through the same monitor, for offline evals and trace review.
- Dates in many forms, relative words against the system prompt's date, lists such as "May 16th or 18th", and shifts the user asked for ("a day later").
- Measured on 1,980 public tau-bench runs: 0.8% of successful runs flagged, all of them real fabrications on review; 2,994 of 2,998 corrupted identifiers caught. See `docs/agent-eval-results.md`.

Answers.

- New derivation: the sum of two cells, within or across rows.
- Fix: a one-letter scale word followed by a hyphenated word is not a scale ("12 T-shirts" is 12, not 12 trillion).

## 0.1.2

- Documentation only: the derivation table, CLI example, and judge example use the sales dataset.

## 0.1.1

- Currency figures are always checked, regardless of size. A "$71" average order value is a claim about the data, not a count of things, and the small-number rule no longer skips it.
- Derived values are found per figure by solving for the partner cell and bisecting, instead of enumerating every pair up front. Typical answers check in about 150 µs; 2,000-row results in about 9 ms.
- A percentage is searched only as a percentage and a plain figure only as a ratio, removing a class of coincidental matches.
- Adjacent-cell sums cover the first `max_rows` rows, like the pairwise search.
- README and examples use a generic sales dataset; the benchmark script is in `benchmarks/`.

## 0.1.0

First release.

- `trace(text, rows)` checks every number in a text against the rows it was written from.
- Derived values: column sums, adjacent-cell sums, differences, ratios, percentages, and percent change, within and across rows.
- Number extraction with thousands separators, decimals, scientific notation, currency, scale words, percent markers, and ranges.
- Evidence from lists of dicts, lists of sequences, `{columns, rows}` mappings, pandas DataFrames, and DB-API cursors, with numeric-string parsing.
- Per-figure report with the matching derivation spelled out, a one-line caveat, JSON output, and a CLI that exits non-zero on untraceable figures.
- Optional `[judge]` extra for a model-based second opinion on comparative words.
- Language-neutral conformance vectors in `tests/vectors/`.
