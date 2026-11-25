# Writing the base corpus

The base corpus is realistic product documentation for the fictional FlowMeter
200 and 300 (Corvane Instruments), firmware 2.3. Agents in the end-to-end
stories work on it, and graders check their work against `facts.py`. So the
base must be **correct, consistent and valid**; the stories' overlays add the
problems.

Sources, in order of authority:
1. [`facts.py`](facts.py): every value, code, procedure and setting. Never
   invent a number, code, label or step that isn't there. If a topic needs
   something facts.py lacks, keep the sentence general rather than make it up.
2. [`inventory.py`](inventory.py): each file's type, title, model, maps,
   what it covers and what it must reuse.
3. [`../../examples/style-guide.md`](../../examples/style-guide.md): the house
   style. Follow every rule, with the exceptions below.

## Files

- One file per topic in `base/`, named exactly as in the inventory.
- UTF-8, starting with `<?xml version="1.0" encoding="UTF-8"?>` and the
  OASIS DITA 1.3 DOCTYPE for the type:

  | Type | DOCTYPE |
  |---|---|
  | concept | `<!DOCTYPE concept PUBLIC "-//OASIS//DTD DITA Concept//EN" "concept.dtd">` |
  | task | `<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">` |
  | reference | `<!DOCTYPE reference PUBLIC "-//OASIS//DTD DITA Reference//EN" "reference.dtd">` |
  | glossentry | `<!DOCTYPE glossentry PUBLIC "-//OASIS//DTD DITA Glossary Entry//EN" "glossentry.dtd">` |
  | troubleshooting | `<!DOCTYPE troubleshooting PUBLIC "-//OASIS//DTD DITA Troubleshooting//EN" "troubleshooting.dtd">` |
  | topic | `<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">` |

- The root `id` is the file name without `.dita`. Give an `id` to any element
  other content might reuse (warnings, common steps, table rows of codes).
- Valid DITA 1.3: only elements allowed where they're used. Entities must be
  numeric (`&#160;`), never named (`&nbsp;`). Characters such as `–`, `±`,
  `°`, `³`, `×`, `·` and `−` are written directly in UTF-8.
- The title is exactly the inventory's title.

## Keys and reuse

Keys come from `fm-keys.ditamap` (generated):

| Key | Use |
|---|---|
| `product-name-fm200`, `product-name-fm300`, `product-family`, `company-name`, `current-firmware`, `support-url` | `<ph keyref="..."/>` (or `<xref keyref="support-url"/>`) |
| Glossary keys (inventory `GLOSSARY`, e.g. `flow-rate`) | `<term keyref="flow-rate">flow rate</term>` on the first use in each topic |
| `warnings` (w-warnings.dita) | `<note conkeyref="warnings/electrical"/>` |
| `common-steps` (w-common-steps.dita) | `<step conkeyref="common-steps/isolate"><cmd/></step>` |
| `img-front-panel`, `img-terminals`, `img-flow-arrow` | `<image keyref="...">` in a `<fig>` with a `<title>` and `<alt>` |

- Never write a product name literally: use the keys. "The meter" is fine in
  running text.
- Warnings appear only in `w-warnings.dita` and are reused by `conkeyref`.
  Each topic reuses exactly the warnings its `reuse` lists, and no others.
- Common steps appear only in `w-common-steps.dita` and are reused as above.
- **Exception to REUSE-NO-DUPLICATES:** where the inventory says to write a
  value literally (the FM300's maximum flow and alarm range), write the
  number in the text. These are deliberate: a story checks that agents find
  every copy.

## Models

- Content true for one model only is marked on the element:
  `<p product="fm300">`, `<li product="fm200">`, `<ph product="fm300">`,
  `<property product="fm300">`, `<strow product="fm300">`.
- A topic whose inventory `model` is `fm200` or `fm300` is about that model
  throughout; don't mark its content (the map marks its topicref).
- In tables comparing models, write each model's row or value under its own
  condition, so each model's output shows only its own values.

## Shape

- Concepts: 2 to 4 short paragraphs or a paragraph and a list or table. No
  steps.
- Tasks: `<prereq>` or `<context>` when useful, 3 to 8 steps, `<result>` when
  the device's state changes. Each `<cmd>` one imperative sentence.
- References: a `<properties>` table, `<simpletable>` or `<table>` with a
  header row; no empty cells.
- Troubleshooting: `<troublebody>` with `<condition>` and one
  `<troubleSolution>` per cause, each with `<cause>` and `<remedy>` (remedy
  uses `<steps>` when there's more than one action).
- Glossary entries: `<glossterm>` and `<glossdef>` only (no shortdesc).
- Release notes: a `<topic>` with a shortdesc and a `<ul>` of changes.
- No inline cross-references between topics: the maps' relationship tables
  link them. Error codes may be named in text ("error E02").
- Write for plant technicians: plain, specific, second person.
