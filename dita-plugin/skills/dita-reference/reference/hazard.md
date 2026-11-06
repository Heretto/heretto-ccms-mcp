# Hazard statement elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `consequence`

Specializes: `topic/li` → `hazard-d/consequence`
Content: `{set-29}*`
Allowed in: `messagepanel`

### `hazardstatement`

Specializes: `topic/note` → `hazard-d/hazardstatement`
Content: `(messagepanel+,hazardsymbol*)`
Allowed in: 53 elements
Attributes:
- `othertype`
- `spectitle`
- `type`: `attention` `caution` `danger` `fastpath` `important` `note` `notice` `other` `remember` `restriction` `tip` `warning` `-dita-use-conref-target`

### `hazardsymbol`

Specializes: `topic/image` → `hazard-d/hazardsymbol`
Content: `(alt?,longdescref?)`
Allowed in: `hazardstatement`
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

### `howtoavoid`

Specializes: `topic/li` → `hazard-d/howtoavoid`
Content: `{set-46}*`
Allowed in: `messagepanel`

### `messagepanel`

Specializes: `topic/ul` → `hazard-d/messagepanel`
Content: `((data|sort-as|data-about)*,typeofhazard,consequence*,howtoavoid+)`
Allowed in: `hazardstatement`
Attributes:
- `spectitle`

### `typeofhazard`

Specializes: `topic/li` → `hazard-d/typeofhazard`
Content: `{set-29}*`
Allowed in: `messagepanel`
