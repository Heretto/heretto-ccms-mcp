# Mathml elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `mathml`

Specializes: `topic/foreign` → `mathml-d/mathml`
Content: `(math|mathmlref|data|sort-as|data-about)*`
Allowed in: 129 elements

### `mathmlref`

Specializes: `topic/xref` → `mathml-d/mathmlref`
Content: `EMPTY`
Allowed in: `mathml`
Attributes:
- `format`: default `mml`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
