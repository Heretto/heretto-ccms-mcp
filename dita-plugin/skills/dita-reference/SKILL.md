---
name: dita-reference
description: The DITA 1.3 language reference, generated from the OASIS DTDs. Gives each element's content model, what it specializes, where it's allowed, and its attributes and values.
when_to_use: When you're unsure whether an element is allowed somewhere, what order its children go in, which attributes it takes, or what values an attribute accepts. Use it before writing markup you're not certain of, and when Heretto reports a document as invalid.
---

# DITA reference

The files in `reference/` are generated from the DTDs that the validator uses,
so what they say is what validation enforces. Don't load them all. Open the one
you need, and search it for the element's heading, such as `` ### `step` ``.

## Reading an entry

```
### `step`

Specializes: `topic/li` → `task/step`
Content: `((note|hazardstatement)*,cmd,(info|substeps)*,stepresult?)`
Allowed in: `steps`, `steps-unordered`
Attributes:
- `importance`: `optional` `required` `-dita-use-conref-target`
```

- **Specializes:** the element's class chain. `task/step` is a specialized
  `topic/li`, so it behaves as a list item where nothing more specific applies.
- **Content:** the DTD's content model. `,` means in this order, `|` means
  either, `?` optional, `*` any number, `+` one or more, and `#PCDATA` text.
- **`{set-N}`:** a long list of elements defined once in
  `reference/content-sets.md`. Search that file for `## set-N`.
- **Allowed in:** the parents that accept the element. Elements allowed in more
  than 24 parents show a count.
- **Attributes:** those particular to this element, or those whose values differ
  from the usual. Attributes most elements share, including `conref`, are in
  `reference/attributes.md`.

MathML and SVG are left out: the DTDs allow them inside `mathml` and `svg`
containers, but they aren't DITA.

## Files

Start with the first group.

| File | Holds |
|---|---|
| `reference/topic.md` | Base topic: `title`, `shortdesc`, `body`, `section`, `p`, `note`, lists, `table`, `xref`, `ph`, `keyword`, `term`, `draft-comment` |
| `reference/map.md` | Base map: `map`, `topicref`, `reltable`, `topicmeta` |
| `reference/mapgroup.md` | `keydef`, `topichead`, `topicgroup`, `mapref` |
| `reference/task.md` | `task`, `steps`, `step`, `cmd`, `prereq`, `context`, `result` |
| `reference/concept.md` | `concept`, `conbody` |
| `reference/reference.md` | `reference`, `refbody`, `properties`, `refsyn` |
| `reference/glossary.md` | `glossentry`, `glossterm`, `glossdef`, `glossgroup` |
| `reference/attributes.md` | Attributes most elements share, and their values |
| `reference/content-sets.md` | The `{set-N}` lists |

Domains and less common types:

| File | Holds |
|---|---|
| `reference/abbrev.md` | `abbreviated-form` |
| `reference/bookmap.md` | `bookmap` and its parts |
| `reference/classify.md` | Subject classification in maps |
| `reference/delay.md` | Delayed conref resolution |
| `reference/ditavalref.md` | DITAVAL references in maps |
| `reference/equation.md` | Equations |
| `reference/glossref.md` | `glossref` |
| `reference/hazard.md` | `hazardstatement` and its parts |
| `reference/hi.md` | `b`, `i`, `u`, `sub`, `sup` |
| `reference/indexing.md` | `index-see`, `index-see-also`, `index-sort-as` |
| `reference/markup.md` | `markupname` |
| `reference/mathml.md` | The `mathml` container |
| `reference/pr.md` | `codeph`, `codeblock`, `apiname`, `parml`, `syntaxdiagram` |
| `reference/relmgmt.md` | Change history in metadata |
| `reference/subject-scheme.md` | Subject scheme maps |
| `reference/svg.md` | The `svg-container` element |
| `reference/sw.md` | `filepath`, `cmdname`, `userinput`, `systemoutput`, `varname` |
| `reference/troubleshooting.md` | `troubleshooting` and its parts |
| `reference/ui.md` | `uicontrol`, `menucascade`, `wintitle`, `shortcut` |
| `reference/ut.md` | Image maps |
| `reference/xml.md` | `xmlelement`, `xmlatt`, `textentity` |
| `reference/xnal.md` | Author and contact details in bookmaps |
