# Mapgroup elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `anchorref`

Specializes: `map/topicref` → `mapgroup-d/anchorref`
Content: `(topicmeta?,{set-21}*)`
Allowed in: 33 elements
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`: default `ditamap`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`: default `anchor`

### `keydef`

Specializes: `map/topicref` → `mapgroup-d/keydef`
Content: `(topicmeta?,{set-13}*)`
Allowed in: 33 elements
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`: required
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`, default `resource-only`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `mapref`

Specializes: `map/topicref` → `mapgroup-d/mapref`
Content: `(topicmeta?,(data|sort-as|data-about)*)`
Allowed in: 33 elements
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`: default `ditamap`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `topicgroup`

Specializes: `map/topicref` → `mapgroup-d/topicgroup`
Content: `(topicmeta?,{set-13}*)`
Allowed in: 33 elements
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `topichead`

Specializes: `map/topicref` → `mapgroup-d/topichead`
Content: `(topicmeta?,{set-13}*)`
Allowed in: 33 elements
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `topicset`

Specializes: `map/topicref` → `mapgroup-d/topicset`
Content: `(topicmeta?,{set-13}*)`
Allowed in: 33 elements
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `id`: required, NMTOKEN
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `topicsetref`

Specializes: `map/topicref` → `mapgroup-d/topicsetref`
Content: `(topicmeta?,{set-21}*)`
Allowed in: 33 elements
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`: default `ditamap`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`: default `topicset`
