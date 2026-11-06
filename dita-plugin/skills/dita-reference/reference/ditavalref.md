# Ditavalref elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `ditavalmeta`

Specializes: `map/topicmeta` → `ditavalref-d/ditavalmeta`
Content: `(navtitle?,dvrResourcePrefix?,dvrResourceSuffix?,dvrKeyscopePrefix?,dvrKeyscopeSuffix?)`
Allowed in: `ditavalref`
Attributes:
- `lockmeta`: `no` `yes` `-dita-use-conref-target`

### `ditavalref`

Specializes: `map/topicref` → `ditavalref-d/ditavalref`
Content: `ditavalmeta*`
Allowed in: `anchorref`, `appendix`, `backmatter`, `chapter`, `draftintro`, `frontmatter`, `glossarylist`, `keydef`, `map`, `notices`, `part`, `preface`, `relcell`, `relcolspec`, `subjectCell`, `topicCell`, `topicapply`, `topicgroup`, `topichead`, `topicref`, `topicset`, `topicsetref`, `topicsubject`
Attributes:
- `format`: default `ditaval`
- `href`
- `navtitle`
- `processing-role`: default `resource-only`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`

### `dvrKeyscopePrefix`

Specializes: `topic/data` → `ditavalref-d/dvrKeyscopePrefix`
Content: `(#PCDATA|text)*`
Allowed in: `ditavalmeta`
Attributes:
- `name`: `dvrKeyscopePrefix`, default `dvrKeyscopePrefix`

### `dvrKeyscopeSuffix`

Specializes: `topic/data` → `ditavalref-d/dvrKeyscopeSuffix`
Content: `(#PCDATA|text)*`
Allowed in: `ditavalmeta`
Attributes:
- `name`: `dvrKeyscopeSuffix`, default `dvrKeyscopeSuffix`

### `dvrResourcePrefix`

Specializes: `topic/data` → `ditavalref-d/dvrResourcePrefix`
Content: `(#PCDATA|text)*`
Allowed in: `ditavalmeta`
Attributes:
- `name`: `dvrResourcePrefix`, default `dvrResourcePrefix`

### `dvrResourceSuffix`

Specializes: `topic/data` → `ditavalref-d/dvrResourceSuffix`
Content: `(#PCDATA|text)*`
Allowed in: `ditavalmeta`
Attributes:
- `name`: `dvrResourceSuffix`, default `dvrResourceSuffix`
