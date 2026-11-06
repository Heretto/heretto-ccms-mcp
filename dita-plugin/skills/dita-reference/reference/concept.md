# Concept elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `conbody`

Specializes: `topic/body` → `concept/conbody`
Content: `({set-64}*,(section|example|conbodydiv)*)`
Allowed in: `concept`

### `conbodydiv`

Specializes: `topic/bodydiv` → `concept/conbodydiv`
Content: `(example|section)*`
Allowed in: `conbody`

### `concept`

Specializes: `topic/topic` → `concept/concept`
Content: `(title,titlealts?,(abstract|shortdesc)?,prolog?,conbody?,related-links?,concept*)`
Allowed in: `concept`
Attributes:
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(topic concept)                            (topic abbrev-d)                            a(props deliveryTarget)                            (topic equation-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic markup-d)                            (topic mathml-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic svg-d)                            (topic ui-d)                            (topic ut-d)                            (topic markup-d xml-d)   `
- `id`: required, ID
- `xmlns:ditaarch`
