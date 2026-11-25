# Example style guide

An example house style for DITA content, used by the agent scenario tests. Every rule has an ID and can be checked by a program, so a test (or a reviewer) can say exactly which rule a document breaks.

Point the server at your own guide with `HERETTO_STYLE_GUIDE=/abs/path/style-guide.md`. Agents get the sections relevant to what they're writing from `get_style_rules`.

To write your own, follow this format:

- The file is Markdown, at most 512 KB.
- Each `##` section has an `Applies to:` line listing, separated by commas, the topic types and elements it covers. `all` means every topic.
- Each rule is a list item that starts with its ID in bold brackets, as below. IDs use uppercase letters and digits, with at least one hyphen, such as `TASK-CMD`. Agents ask for rules by these IDs.

## General

Applies to: all

- **[GEN-PRODUCT-KEY]** Never write the product name in a topic. Use the key: `<ph keyref="product-name"/>`. The product name is defined once, in the map's key definitions.
- **[GEN-BANNED-WORDS]** Don't use "please", "simply", "just", "easy", "easily" or "obviously".
- **[GEN-PERSON]** Address the reader as "you". Don't use "we", "our" or "us".
- **[GEN-UI-LABELS]** Put every button, key, menu and screen label in `<uicontrol>`, exactly as it appears on the device or screen.
- **[GEN-IDS]** A topic's root `id` is its file name without the extension, for example `t-calibrating` for `t-calibrating.dita`.

## Files and folders

Applies to: all, map, image

- **[FILE-NAMES]** File names are lowercase words separated by hyphens. Prefix them by type: `c-` concept, `t-` task, `r-` reference, `g-` glossary entry, `w-` reusable warehouse topic. Maps end in `.ditamap`.
- **[FILE-IMAGES]** Images go in an `images` folder next to the topics. Image file names are lowercase and hyphenated.

## Titles

Applies to: all, title

- **[TITLE-TASK]** Task titles start with a gerund: "Calibrating the meter", not "Calibrate the meter" or "How to calibrate".
- **[TITLE-CONCEPT]** Concept titles are noun phrases: "About the front panel" or "Flow measurement". They don't start with a gerund or "How to".
- **[TITLE-REFERENCE]** Reference titles are nouns naming what's listed: "Specifications" or "Error codes".
- **[TITLE-CASE]** Titles use sentence case: capitalize only the first word and proper nouns.

## Short descriptions

Applies to: all, shortdesc

- **[SHORTDESC-REQUIRED]** Every topic, except glossary entries, has a `<shortdesc>`.
- **[SHORTDESC-FORM]** A short description is one sentence of at most 30 words, ending with a period.

## Tasks

Applies to: task, steps, step, cmd

- **[TASK-STEPS]** Use `<steps>` for two or more steps, and `<steps-unordered>` only when order doesn't matter.
- **[TASK-CMD]** Each `<cmd>` is one action, in one imperative sentence of at most 25 words, ending with a period: "Press <uicontrol>CAL</uicontrol>." A second action ("Clean the sensor, and check the electrodes") is a step of its own.
- **[TASK-RESULT]** A task that changes the device's state ends with a `<result>`.
- **[TASK-PREREQ]** List anything needed before starting in `<prereq>`, not in the first step.

## Concepts

Applies to: concept

- **[CONCEPT-NO-STEPS]** Concepts explain; they don't contain procedures. Put steps in a task and link to it.

## Reference

Applies to: reference, properties, simpletable, table

- **[REF-TABLES]** Present specifications as `<properties>` or a table with a header row. Every cell has content; use "None" rather than leaving a cell empty.

## Hazards and reuse

Applies to: all, note, hazardstatement

- **[HAZARD-REUSE]** Write warnings and cautions once, in the warehouse topic `w-warnings.dita`, and reuse them with `conkeyref`. Never write a warning inline.
- **[REUSE-NO-DUPLICATES]** Text that appears in more than one topic is written once and reused, by conkeyref or a key.

## Images

Applies to: image, fig

- **[IMAGE-ALT]** Every `<image>` has `<alt>` text describing what it shows.
- **[IMAGE-KEYS]** Reference images through keys (`<image keyref="img-front-panel">`), defined in the map, not by file path.
- **[IMAGE-FIG]** Images that illustrate a step or a concept are in a `<fig>` with a `<title>`.

## Glossary

Applies to: glossentry, glossary, term

- **[GLOSS-TERMS]** Define each product-specific term once, as a `<glossentry>` (file prefix `g-`). Mark the first use of a term in each topic with `<term keyref="...">`.

## Maps and linking

Applies to: map, reltable, topicref, keydef

- **[MAP-KEYS]** Define keys for the product name, every image, every glossary entry and the warehouse topic in the map (or a submap of key definitions).
- **[MAP-RELTABLE]** Link tasks to the concepts and references they depend on with a `<reltable>`, not with inline cross-references.
- **[MAP-TITLE]** A map has a `<title>` naming the product and the document, for example "FlowMeter 200 installation and calibration guide".

## Review

Applies to: all, review

- **[REVIEW-COMMENTS]** Reviewers raise issues as Review panel comments (`add_comment`), one issue per comment, anchored on the exact text and naming the rule ID, for example "[TASK-CMD] Two actions in one step". Concrete wording fixes may be proposed with `suggest_change`.
- **[REVIEW-RESOLVE]** Authors resolve every draft comment raised on their work: fix the issue and mark it `completed`, or mark it `rejected` with the reason in the commit. None of these is left `open` when work is finished. Comments that other people left for someone else stay as they are.
