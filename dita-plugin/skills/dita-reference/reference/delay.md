# Delay elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `anchorid`

Specializes: `topic/keyword` → `delay-d/anchorid`
Content: `EMPTY`
Allowed in: `exportanchors`
Attributes:
- `id`: required, NMTOKEN
- `keyref`

### `anchorkey`

Specializes: `topic/keyword` → `delay-d/anchorkey`
Content: `EMPTY`
Allowed in: `exportanchors`
Attributes:
- `keyref`: required

### `exportanchors`

Specializes: `topic/keywords` → `delay-d/exportanchors`
Content: `(anchorid|anchorkey)*`
Allowed in: `bookmeta`, `topicmeta`
