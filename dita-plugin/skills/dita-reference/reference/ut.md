# Utility elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `area`

Specializes: `topic/figgroup` → `ut-d/area`
Content: `(shape,coords,xref)`
Allowed in: `imagemap`

### `coords`

Specializes: `topic/ph` → `ut-d/coords`
Content: `{set-1}*`
Allowed in: `area`
Attributes:
- `keyref`

### `imagemap`

Specializes: `topic/fig` → `ut-d/imagemap`
Content: `(image,area+)`
Allowed in: 46 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`

### `shape`

Specializes: `topic/keyword` → `ut-d/shape`
Content: `(#PCDATA|text)*`
Allowed in: `area`
Attributes:
- `keyref`

### `sort-as`

Specializes: `topic/data` → `ut-d/sort-as`
Content: `{set-2}*`
Allowed in: 198 elements
Attributes:
- `name`: default `sort-as`
- `value`
