# Base map elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `anchor`

Specializes: `map/anchor`
Content: `EMPTY`
Allowed in: `keydef`, `map`, `subjectScheme`, `topicgroup`, `topichead`, `topicref`, `topicset`
Attributes:
- `id`: required, ID

### `map`

Specializes: `map/map`
Content: `(title?,topicmeta?,{set-57}*)`
Allowed in: root only
Attributes:
- `anchorref`
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(map mapgroup-d)                            (topic abbrev-d)                            (topic delay-d)                            a(props deliveryTarget)                            (map ditavalref-d)                            (map glossref-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic markup-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic ui-d)                            (topic ut-d)                            (topic markup-d xml-d)   `
- `format`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `title`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`
- `xmlns:ditaarch`

### `navref`

Specializes: `map/navref`
Content: `EMPTY`
Allowed in: `keydef`, `map`, `subjectScheme`, `topicgroup`, `topichead`, `topicref`, `topicset`
Attributes:
- `keyref`
- `mapref`

### `relcell`

Specializes: `map/relcell`
Content: `{set-21}*`
Allowed in: `relrow`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`

### `relcolspec`

Specializes: `map/relcolspec`
Content: `(title?,topicmeta?,(topicref|anchorref|keydef|mapref|topicgroup|topichead|topicset|topicsetref|ditavalref|glossref)*)`
Allowed in: `relheader`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`

### `relheader`

Specializes: `map/relheader`
Content: `relcolspec+`
Allowed in: `reltable`

### `relrow`

Specializes: `map/relrow`
Content: `relcell*`
Allowed in: `reltable`

### `reltable`

Specializes: `map/reltable`
Content: `(title?,topicmeta?,relheader?,relrow+)`
Allowed in: `bookmap`, `map`, `subjectScheme`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `title`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`

### `topicmeta`

Specializes: `map/topicmeta`
Content: `(navtitle?,linktext?,searchtitle?,shortdesc?,author*,source?,publisher?,copyright*,critdates?,permissions?,(metadata|change-historylist)*,audience*,category*,(keywords|exportanchors)*,prodinfo*,othermeta*,resourceid*,ux-window*,(data|sort-as|data-about|foreign|unknown)*)`
Allowed in: 33 elements
Attributes:
- `lockmeta`: `no` `yes` `-dita-use-conref-target`

### `topicref`

Specializes: `map/topicref`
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

### `ux-window`

Specializes: `map/ux-window`
Content: `EMPTY`
Allowed in: `bookmeta`, `topicmeta`
Attributes:
- `features`
- `full-screen`: `yes` `no` `-dita-use-conref-target`, default `no`
- `height`
- `left`
- `name`: required
- `on-top`: `yes` `no` `-dita-use-conref-target`, default `no`
- `relative`: `yes` `no` `-dita-use-conref-target`, default `no`
- `top`
- `width`
