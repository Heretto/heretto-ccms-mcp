# Glossary elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `glossAbbreviation`

Specializes: `topic/title` → `concept/title` → `glossentry/glossAbbreviation`
Content: `{set-12}*`
Allowed in: `glossAlt`

### `glossAcronym`

Specializes: `topic/title` → `concept/title` → `glossentry/glossAcronym`
Content: `{set-12}*`
Allowed in: `glossAlt`

### `glossAlt`

Specializes: `topic/section` → `concept/section` → `glossentry/glossAlt`
Content: `((glossAbbreviation|glossAcronym|glossShortForm|glossSynonym)?,glossStatus?,glossProperty*,glossUsage?,(note|hazardstatement)*,glossAlternateFor*)`
Allowed in: `glossBody`

### `glossAlternateFor`

Specializes: `topic/xref` → `concept/xref` → `glossentry/glossAlternateFor`
Content: `EMPTY`
Allowed in: `glossAlt`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `glossBody`

Specializes: `topic/body` → `concept/conbody` → `glossentry/glossBody`
Content: `(glossPartOfSpeech?,glossStatus?,glossProperty*,glossSurfaceForm?,glossUsage?,glossScopeNote?,glossSymbol*,(note|hazardstatement)*,glossAlt*)`
Allowed in: `glossentry`

### `glossPartOfSpeech`

Specializes: `topic/data` → `concept/data` → `glossentry/glossPartOfSpeech`
Content: `EMPTY`
Allowed in: `glossBody`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `glossProperty`

Specializes: `topic/data` → `concept/data` → `glossentry/glossProperty`
Content: `{set-9}*`
Allowed in: `glossAlt`, `glossBody`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `glossScopeNote`

Specializes: `topic/note` → `concept/note` → `glossentry/glossScopeNote`
Content: `{set-15}*`
Allowed in: `glossBody`
Attributes:
- `othertype`
- `type`: `attention` `caution` `danger` `fastpath` `important` `note` `notice` `other` `remember` `restriction` `tip` `warning` `-dita-use-conref-target`

### `glossShortForm`

Specializes: `topic/title` → `concept/title` → `glossentry/glossShortForm`
Content: `{set-12}*`
Allowed in: `glossAlt`

### `glossStatus`

Specializes: `topic/data` → `concept/data` → `glossentry/glossStatus`
Content: `EMPTY`
Allowed in: `glossAlt`, `glossBody`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `glossSurfaceForm`

Specializes: `topic/p` → `concept/p` → `glossentry/glossSurfaceForm`
Content: `{set-12}*`
Allowed in: `glossBody`

### `glossSymbol`

Specializes: `topic/image` → `concept/image` → `glossentry/glossSymbol`
Content: `(alt?,longdescref?)`
Allowed in: `glossBody`
Attributes:
- `align`
- `height`: NMTOKEN
- `href`
- `keyref`
- `longdescref`
- `placement`: `break` `inline` `-dita-use-conref-target`, default `inline`
- `scale`: NMTOKEN
- `scalefit`: `yes` `no` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `width`: NMTOKEN

### `glossSynonym`

Specializes: `topic/title` → `concept/title` → `glossentry/glossSynonym`
Content: `{set-12}*`
Allowed in: `glossAlt`

### `glossUsage`

Specializes: `topic/note` → `concept/note` → `glossentry/glossUsage`
Content: `{set-15}*`
Allowed in: `glossAlt`, `glossBody`
Attributes:
- `othertype`
- `type`: `attention` `caution` `danger` `fastpath` `important` `note` `notice` `other` `remember` `restriction` `tip` `warning` `-dita-use-conref-target`

### `glossdef`

Specializes: `topic/abstract` → `concept/abstract` → `glossentry/glossdef`
Content: `{set-23}*`
Allowed in: `glossentry`

### `glossentry`

Specializes: `topic/topic` → `concept/concept` → `glossentry/glossentry`
Content: `(glossterm,glossdef?,prolog?,glossBody?,related-links?,no-topic-nesting*)`
Allowed in: `glossgroup`
Attributes:
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(topic concept)                            (topic concept glossentry)                            (topic concept glossgroup)                            a(props deliveryTarget)                            (topic equation-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic abbrev-d)                            (topic markup-d)                            (topic mathml-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic svg-d)                            (topic ui-d)                            (topic ut-d)                            (topic markup-d xml-d)   `
- `id`: required, ID
- `xmlns:ditaarch`

### `glossgroup`

Specializes: `topic/topic` → `concept/concept` → `glossgroup/glossgroup`
Content: `(title,prolog?,(glossgroup|glossentry)*)`
Allowed in: `glossgroup`
Attributes:
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(topic concept)                            (topic concept glossentry)                            (topic concept glossgroup)                            a(props deliveryTarget)                            (topic equation-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic abbrev-d)                            (topic markup-d)                            (topic mathml-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic svg-d)                            (topic ui-d)                            (topic ut-d)                            (topic markup-d xml-d)   `
- `id`: required, ID
- `xmlns:ditaarch`

### `glossterm`

Specializes: `topic/title` → `concept/title` → `glossentry/glossterm`
Content: `{set-14}*`
Allowed in: `glossentry`
