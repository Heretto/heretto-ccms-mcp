# Subject-scheme elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `attributedef`

Specializes: `topic/data` → `subjectScheme/attributedef`
Content: `(data|sort-as|data-about)*`
Allowed in: `enumerationdef`
Attributes:
- `name`: required

### `defaultSubject`

Specializes: `map/topicref` → `subjectScheme/defaultSubject`
Content: `(data|sort-as|data-about)*`
Allowed in: `enumerationdef`
Attributes:
- `cascade`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `elementdef`

Specializes: `topic/data` → `subjectScheme/elementdef`
Content: `(data|sort-as|data-about)*`
Allowed in: `enumerationdef`
Attributes:
- `name`: required

### `enumerationdef`

Specializes: `map/topicref` → `subjectScheme/enumerationdef`
Content: `(elementdef?,attributedef,subjectdef+,defaultSubject?,(data|sort-as|data-about)*)`
Allowed in: `subjectScheme`

### `hasInstance`

Specializes: `map/topicref` → `subjectScheme/hasInstance`
Content: `(topicmeta?,{set-10}*)`
Allowed in: `subjectScheme`, `subjectdef`
Attributes:
- `cascade`
- `format`
- `href`
- `keyref`
- `keys`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `hasKind`

Specializes: `map/topicref` → `subjectScheme/hasKind`
Content: `(topicmeta?,{set-10}*)`
Allowed in: `subjectScheme`, `subjectdef`
Attributes:
- `cascade`
- `format`
- `href`
- `keyref`
- `keys`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `hasNarrower`

Specializes: `map/topicref` → `subjectScheme/hasNarrower`
Content: `(topicmeta?,{set-10}*)`
Allowed in: `subjectScheme`, `subjectdef`
Attributes:
- `cascade`
- `format`
- `href`
- `keyref`
- `keys`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `hasPart`

Specializes: `map/topicref` → `subjectScheme/hasPart`
Content: `(topicmeta?,{set-10}*)`
Allowed in: `subjectScheme`, `subjectdef`
Attributes:
- `cascade`
- `format`
- `href`
- `keyref`
- `keys`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `hasRelated`

Specializes: `map/topicref` → `subjectScheme/hasRelated`
Content: `(topicmeta?,{set-10}*)`
Allowed in: `subjectScheme`, `subjectdef`
Attributes:
- `cascade`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `href`
- `keyref`
- `keys`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `relatedSubjects`

Specializes: `map/topicref` → `subjectScheme/relatedSubjects`
Content: `{set-30}*`
Allowed in: `subjectScheme`
Attributes:
- `cascade`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`, default `family`
- `format`
- `href`
- `keyref`
- `keys`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`, default `normal`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `schemeref`

Specializes: `map/topicref` → `subjectScheme/schemeref`
Content: `(topicmeta?,(data|sort-as|data-about)*)`
Allowed in: `subjectScheme`
Attributes:
- `cascade`
- `format`: default `ditamap`
- `href`
- `keyref`
- `keys`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`: default `scheme`

### `subjectHead`

Specializes: `map/topicref` → `subjectScheme/subjectHead`
Content: `(subjectHeadMeta?,{set-10}*)`
Allowed in: `hasInstance`, `hasKind`, `hasNarrower`, `hasPart`, `hasRelated`, `subjectHead`, `subjectScheme`, `subjectdef`
Attributes:
- `collection-type`: `sequence` `unordered` `-dita-use-conref-target`
- `linking`: `normal`, default `normal`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`

### `subjectHeadMeta`

Specializes: `map/topicmeta` → `subjectScheme/subjectHeadMeta`
Content: `(navtitle?,shortdesc?)`
Allowed in: `subjectHead`
Attributes:
- `lockmeta`: `no` `yes` `-dita-use-conref-target`

### `subjectRel`

Specializes: `map/relrow` → `subjectScheme/subjectRel`
Content: `subjectRole+`
Allowed in: `subjectRelTable`

### `subjectRelHeader`

Specializes: `map/relrow` → `subjectScheme/subjectRelHeader`
Content: `subjectRole+`
Allowed in: `subjectRelTable`

### `subjectRelTable`

Specializes: `map/reltable` → `subjectScheme/subjectRelTable`
Content: `(title?,topicmeta?,subjectRelHeader?,subjectRel+)`
Allowed in: `subjectScheme`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`, default `resource-only`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`

### `subjectRole`

Specializes: `map/relcell` → `subjectScheme/subjectRole`
Content: `{set-30}*`
Allowed in: `subjectRel`, `subjectRelHeader`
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

### `subjectScheme`

Specializes: `map/map` → `subjectScheme/subjectScheme`
Content: `(title?,topicmeta?,{set-58}*)`
Allowed in: root only
Attributes:
- `anchorref`
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(map mapgroup-d)                            (map subjectScheme)                            a(props deliveryTarget)                            (topic hazard-d)                            (topic hi-d)                            (topic ut-d)   `
- `format`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`, default `resource-only`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`
- `xmlns:ditaarch`

### `subjectdef`

Specializes: `map/topicref` → `subjectScheme/subjectdef`
Content: `(topicmeta?,{set-61}*)`
Allowed in: `enumerationdef`, `hasInstance`, `hasKind`, `hasNarrower`, `hasPart`, `hasRelated`, `relatedSubjects`, `subjectHead`, `subjectRole`, `subjectScheme`, `subjectdef`
Attributes:
- `cascade`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`
