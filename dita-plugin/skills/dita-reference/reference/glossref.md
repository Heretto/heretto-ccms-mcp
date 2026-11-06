# Glossref elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `glossref`

Specializes: `map/topicref` → `glossref-d/glossref`
Content: `topicmeta?`
Allowed in: `anchorref`, `keydef`, `map`, `relcell`, `relcolspec`, `subjectCell`, `topicCell`, `topicapply`, `topicgroup`, `topichead`, `topicref`, `topicset`, `topicsetref`, `topicsubject`
Attributes:
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`: required
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`, default `none`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`, default `no`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`, default `no`
- `toc`: `no` `yes` `-dita-use-conref-target`, default `no`
- `type`
