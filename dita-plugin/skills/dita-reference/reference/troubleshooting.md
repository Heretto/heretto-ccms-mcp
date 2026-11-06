# Troubleshooting elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `cause`

Specializes: `topic/section` → `troubleshooting/cause`
Content: `(title?,{set-31}*)?`
Allowed in: `troubleSolution`
Attributes:
- `spectitle`

### `condition`

Specializes: `topic/section` → `troubleshooting/condition`
Content: `(title?,{set-31}*)?`
Allowed in: `troublebody`
Attributes:
- `spectitle`

### `remedy`

Specializes: `topic/section` → `troubleshooting/remedy`
Content: `(title?,responsibleParty?,(steps|steps-unordered|steps-informal))`
Allowed in: `troubleSolution`
Attributes:
- `spectitle`

### `responsibleParty`

Specializes: `topic/p` → `troubleshooting/responsibleParty`
Content: `{set-24}*`
Allowed in: `remedy`

### `troubleSolution`

Specializes: `topic/bodydiv` → `troubleshooting/troubleSolution`
Content: `(cause*,remedy*)`
Allowed in: `troublebody`

### `troublebody`

Specializes: `topic/body` → `troubleshooting/troublebody`
Content: `(condition?,troubleSolution+)?`
Allowed in: `troubleshooting`

### `troubleshooting`

Specializes: `topic/topic` → `troubleshooting/troubleshooting`
Content: `(title,titlealts?,(abstract|shortdesc)?,prolog?,troublebody?,related-links?,task*)`
Allowed in: root only
Attributes:
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(topic task)                            (topic troubleshooting++task) (topic task)                            (topic abbrev-d)                            a(props deliveryTarget)                            (topic equation-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic markup-d)                            (topic mathml-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic svg-d)                            (topic ui-d)                            (topic ut-d)                            (topic markup-d xml-d)                            (topic task strictTaskbody-c)   `
- `id`: required, ID
- `xmlns:ditaarch`
