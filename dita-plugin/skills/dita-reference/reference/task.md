# Task elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `chdesc`

Specializes: `topic/stentry` → `task/chdesc`
Content: `{set-4}*`
Allowed in: `chrow`
Attributes:
- `specentry`

### `chdeschd`

Specializes: `topic/stentry` → `task/chdeschd`
Content: `{set-4}*`
Allowed in: `chhead`
Attributes:
- `specentry`

### `chhead`

Specializes: `topic/sthead` → `task/chhead`
Content: `(choptionhd,chdeschd)`
Allowed in: `choicetable`

### `choice`

Specializes: `topic/li` → `task/choice`
Content: `{set-11}*`
Allowed in: `choices`

### `choices`

Specializes: `topic/ul` → `task/choices`
Content: `((data|sort-as|data-about)*,choice+)`
Allowed in: `step`

### `choicetable`

Specializes: `topic/simpletable` → `task/choicetable`
Content: `(chhead?,chrow+)`
Allowed in: `step`
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `keycol`: NMTOKEN, default `1`
- `refcols`: NMTOKENS
- `relcolwidth`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`

### `choption`

Specializes: `topic/stentry` → `task/choption`
Content: `{set-4}*`
Allowed in: `chrow`
Attributes:
- `specentry`

### `choptionhd`

Specializes: `topic/stentry` → `task/choptionhd`
Content: `{set-4}*`
Allowed in: `chhead`
Attributes:
- `specentry`

### `chrow`

Specializes: `topic/strow` → `task/chrow`
Content: `(choption,chdesc)`
Allowed in: `choicetable`

### `cmd`

Specializes: `topic/ph` → `task/cmd`
Content: `{set-8}*`
Allowed in: `step`, `substep`
Attributes:
- `keyref`

### `context`

Specializes: `topic/section` → `task/context`
Content: `{set-6}*`
Allowed in: `taskbody`

### `info`

Specializes: `topic/itemgroup` → `task/info`
Content: `{set-7}*`
Allowed in: `step`, `substep`

### `postreq`

Specializes: `topic/section` → `task/postreq`
Content: `{set-6}*`
Allowed in: `taskbody`

### `prereq`

Specializes: `topic/section` → `task/prereq`
Content: `{set-6}*`
Allowed in: `taskbody`

### `result`

Specializes: `topic/section` → `task/result`
Content: `{set-6}*`
Allowed in: `taskbody`

### `step`

Specializes: `topic/li` → `task/step`
Content: `((note|hazardstatement)*,cmd,(choices|choicetable|info|itemgroup|stepxmp|substeps|tutorialinfo)*,stepresult?,steptroubleshooting?)`
Allowed in: `steps`, `steps-unordered`
Attributes:
- `importance`: `optional` `required` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `stepresult`

Specializes: `topic/itemgroup` → `task/stepresult`
Content: `{set-7}*`
Allowed in: `step`, `substep`

### `steps`

Specializes: `topic/ol` → `task/steps`
Content: `((data|sort-as|data-about)*,(stepsection?,step)+)`
Allowed in: `remedy`, `taskbody`

### `steps-informal`

Specializes: `topic/section` → `task/steps-informal`
Content: `{set-6}*`
Allowed in: `remedy`

### `steps-unordered`

Specializes: `topic/ul` → `task/steps-unordered`
Content: `((data|sort-as|data-about)*,(stepsection?,step)+)`
Allowed in: `remedy`, `taskbody`

### `stepsection`

Specializes: `topic/li` → `task/stepsection`
Content: `{set-11}*`
Allowed in: `steps`, `steps-unordered`

### `steptroubleshooting`

Specializes: `topic/itemgroup` → `task/steptroubleshooting`
Content: `{set-7}*`
Allowed in: `step`

### `stepxmp`

Specializes: `topic/itemgroup` → `task/stepxmp`
Content: `{set-7}*`
Allowed in: `step`, `substep`

### `substep`

Specializes: `topic/li` → `task/substep`
Content: `((note|hazardstatement)*,cmd,(info|itemgroup|stepxmp|tutorialinfo)*,stepresult?)`
Allowed in: `substeps`
Attributes:
- `importance`: `optional` `required` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `substeps`

Specializes: `topic/ol` → `task/substeps`
Content: `((data|sort-as|data-about)*,substep+)`
Allowed in: `step`

### `task`

Specializes: `topic/topic` → `task/task`
Content: `(title,titlealts?,(abstract|shortdesc)?,prolog?,taskbody?,related-links?,task*)`
Allowed in: `task`, `troubleshooting`
Attributes:
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(topic task)                            (topic abbrev-d)                            a(props deliveryTarget)                            (topic equation-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic markup-d)                            (topic mathml-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic svg-d)                            (topic ui-d)                            (topic ut-d)                            (topic markup-d xml-d)                            (topic task strictTaskbody-c)   `
- `id`: required, ID
- `xmlns:ditaarch`

### `taskbody`

Specializes: `topic/body` → `task/taskbody`
Content: `(prereq?,context?,(steps|steps-unordered)?,result?,tasktroubleshooting?,example?,postreq?)`
Allowed in: `task`

### `tasktroubleshooting`

Specializes: `topic/section` → `task/tasktroubleshooting`
Content: `{set-6}*`
Allowed in: `taskbody`

### `tutorialinfo`

Specializes: `topic/itemgroup` → `task/tutorialinfo`
Content: `{set-7}*`
Allowed in: `step`, `substep`
