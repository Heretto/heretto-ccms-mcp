# Equation elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `equation-block`

Specializes: `topic/div` → `equation-d/equation-block`
Content: `{set-42}*`
Allowed in: 52 elements

### `equation-figure`

Specializes: `topic/fig` → `equation-d/equation-figure`
Content: `(title?,desc?,{set-32}*)`
Allowed in: 46 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`

### `equation-inline`

Specializes: `topic/ph` → `equation-d/equation-inline`
Content: `{set-8}*`
Allowed in: 96 elements

### `equation-number`

Specializes: `topic/ph` → `equation-d/equation-number`
Content: `{set-54}*`
Allowed in: `equation-block`
