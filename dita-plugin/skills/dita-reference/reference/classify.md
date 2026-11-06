# Classify elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `subjectCell`

Specializes: `map/relcell` → `classify-d/subjectCell`
Content: `{set-20}*`
Allowed in: `topicSubjectHeader`, `topicSubjectRow`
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

### `subjectref`

Specializes: `map/topicref` → `classify-d/subjectref`
Content: `(topicmeta?,(data|sort-as|data-about)*)`
Allowed in: `subjectCell`, `topicapply`, `topicsubject`
Attributes:
- `cascade`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `href`
- `keyref`
- `keys`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`, default `resource-only`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`

### `topicCell`

Specializes: `map/relcell` → `classify-d/topicCell`
Content: `{set-60}+`
Allowed in: `topicSubjectHeader`, `topicSubjectRow`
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

### `topicSubjectHeader`

Specializes: `map/relrow` → `classify-d/topicSubjectHeader`
Content: `(topicCell,subjectCell+)`
Allowed in: `topicSubjectTable`

### `topicSubjectRow`

Specializes: `map/relrow` → `classify-d/topicSubjectRow`
Content: `(topicCell,subjectCell+)`
Allowed in: `topicSubjectTable`

### `topicSubjectTable`

Specializes: `map/reltable` → `classify-d/topicSubjectTable`
Content: `(title?,topicmeta?,topicSubjectHeader?,topicSubjectRow+)`
Allowed in: root only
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

### `topicapply`

Specializes: `map/topicref` → `classify-d/topicapply`
Content: `(topicmeta?,{set-20}*)`
Allowed in: `subjectCell`, `topicCell`, `topicapply`, `topicsubject`
Attributes:
- `cascade`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `href`
- `keyref`
- `keys`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`, default `resource-only`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`

### `topicsubject`

Specializes: `map/topicref` → `classify-d/topicsubject`
Content: `(topicmeta?,{set-20}*)`
Allowed in: `subjectCell`, `topicCell`, `topicapply`, `topicsubject`
Attributes:
- `cascade`
- `format`
- `href`
- `keyref`
- `keys`
- `navtitle`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`, default `resource-only`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`
