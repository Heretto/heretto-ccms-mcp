# Reference elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `propdesc`

Specializes: `topic/stentry` → `reference/propdesc`
Content: `{set-16}*`
Allowed in: `property`
Attributes:
- `specentry`

### `propdeschd`

Specializes: `topic/stentry` → `reference/propdeschd`
Content: `{set-4}*`
Allowed in: `prophead`
Attributes:
- `specentry`

### `properties`

Specializes: `topic/simpletable` → `reference/properties`
Content: `(prophead?,property+)`
Allowed in: `refbody`, `refbodydiv`
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `keycol`: NMTOKEN
- `refcols`: NMTOKENS
- `relcolwidth`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`

### `property`

Specializes: `topic/strow` → `reference/property`
Content: `(proptype?,propvalue?,propdesc?)`
Allowed in: `properties`

### `prophead`

Specializes: `topic/sthead` → `reference/prophead`
Content: `(proptypehd?,propvaluehd?,propdeschd?)`
Allowed in: `properties`

### `proptype`

Specializes: `topic/stentry` → `reference/proptype`
Content: `{set-8}*`
Allowed in: `property`
Attributes:
- `specentry`

### `proptypehd`

Specializes: `topic/stentry` → `reference/proptypehd`
Content: `{set-4}*`
Allowed in: `prophead`
Attributes:
- `specentry`

### `propvalue`

Specializes: `topic/stentry` → `reference/propvalue`
Content: `{set-8}*`
Allowed in: `property`
Attributes:
- `specentry`

### `propvaluehd`

Specializes: `topic/stentry` → `reference/propvaluehd`
Content: `{set-4}*`
Allowed in: `prophead`
Attributes:
- `specentry`

### `refbody`

Specializes: `topic/body` → `reference/refbody`
Content: `{set-33}*`
Allowed in: `reference`

### `refbodydiv`

Specializes: `topic/bodydiv` → `reference/refbodydiv`
Content: `{set-33}*`
Allowed in: `refbody`, `refbodydiv`

### `reference`

Specializes: `topic/topic` → `reference/reference`
Content: `(title,titlealts?,(abstract|shortdesc)?,prolog?,refbody?,related-links?,reference*)`
Allowed in: `reference`
Attributes:
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(topic reference)                            (topic abbrev-d)                            a(props deliveryTarget)                            (topic equation-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic markup-d)                            (topic mathml-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic svg-d)                            (topic ui-d)                            (topic ut-d)                            (topic markup-d xml-d)   `
- `id`: required, ID
- `xmlns:ditaarch`

### `refsyn`

Specializes: `topic/section` → `reference/refsyn`
Content: `{set-22}*`
Allowed in: `refbody`, `refbodydiv`
Attributes:
- `spectitle`
