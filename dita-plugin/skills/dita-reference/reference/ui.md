# User interface elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `menucascade`

Specializes: `topic/ph` → `ui-d/menucascade`
Content: `uicontrol+`
Allowed in: 100 elements
Attributes:
- `keyref`

### `screen`

Specializes: `topic/pre` → `ui-d/screen`
Content: `{set-43}*`
Allowed in: 52 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`
- `xml:space`: `preserve`

### `shortcut`

Specializes: `topic/keyword` → `ui-d/shortcut`
Content: `(#PCDATA|text)*`
Allowed in: `uicontrol`
Attributes:
- `keyref`

### `uicontrol`

Specializes: `topic/ph` → `ui-d/uicontrol`
Content: `{set-49}*`
Allowed in: 101 elements
Attributes:
- `keyref`

### `wintitle`

Specializes: `topic/keyword` → `ui-d/wintitle`
Content: `(#PCDATA|text)*`
Allowed in: 160 elements
Attributes:
- `keyref`
