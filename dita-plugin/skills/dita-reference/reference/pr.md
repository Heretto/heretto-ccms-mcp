# Programming elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `apiname`

Specializes: `topic/keyword` → `pr-d/apiname`
Content: `(#PCDATA|text)*`
Allowed in: 160 elements
Attributes:
- `keyref`

### `codeblock`

Specializes: `topic/pre` → `pr-d/codeblock`
Content: `{set-40}*`
Allowed in: 52 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`
- `xml:space`: `preserve`

### `codeph`

Specializes: `topic/ph` → `pr-d/codeph`
Content: `{set-44}*`
Allowed in: 101 elements

### `coderef`

Specializes: `topic/xref` → `pr-d/coderef`
Content: `EMPTY`
Allowed in: `codeblock`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `delim`

Specializes: `topic/ph` → `pr-d/delim`
Content: `{set-1}*`
Allowed in: `groupchoice`, `groupcomp`, `groupseq`, `synph`
Attributes:
- `importance`: `optional` `required` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `fragment`

Specializes: `topic/figgroup` → `pr-d/fragment`
Content: `(title?,(fragref|groupchoice|groupcomp|groupseq|synnote|synnoteref)*)`
Allowed in: `synblk`, `syntaxdiagram`

### `fragref`

Specializes: `topic/xref` → `pr-d/fragref`
Content: `{set-26}*`
Allowed in: `fragment`, `groupchoice`, `groupcomp`, `groupseq`, `synblk`, `syntaxdiagram`
Attributes:
- `href`
- `importance`: `optional` `required` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `groupchoice`

Specializes: `topic/figgroup` → `pr-d/groupchoice`
Content: `(title?,repsep?,(delim|fragref|groupchoice|groupcomp|groupseq|kwd|oper|sep|synnote|synnoteref|var)*)`
Allowed in: `fragment`, `groupchoice`, `groupcomp`, `groupseq`, `synblk`, `syntaxdiagram`
Attributes:
- `importance`: `default` `required` `optional` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `groupcomp`

Specializes: `topic/figgroup` → `pr-d/groupcomp`
Content: `(title?,repsep?,(delim|fragref|groupchoice|groupcomp|groupseq|kwd|oper|sep|synnote|synnoteref|var)*)`
Allowed in: `fragment`, `groupchoice`, `groupcomp`, `groupseq`, `synblk`, `syntaxdiagram`
Attributes:
- `importance`: `default` `required` `optional` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `groupseq`

Specializes: `topic/figgroup` → `pr-d/groupseq`
Content: `(title?,repsep?,(delim|fragref|groupchoice|groupcomp|groupseq|kwd|oper|sep|synnote|synnoteref|var)*)`
Allowed in: `fragment`, `groupchoice`, `groupcomp`, `groupseq`, `synblk`, `syntaxdiagram`
Attributes:
- `importance`: `default` `required` `optional` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `kwd`

Specializes: `topic/keyword` → `pr-d/kwd`
Content: `(#PCDATA|text)*`
Allowed in: `groupchoice`, `groupcomp`, `groupseq`, `synph`
Attributes:
- `importance`: `default` `required` `optional` `-dita-use-conref-target`
- `keyref`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `oper`

Specializes: `topic/ph` → `pr-d/oper`
Content: `{set-1}*`
Allowed in: `groupchoice`, `groupcomp`, `groupseq`, `synph`
Attributes:
- `importance`: `default` `optional` `required` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `option`

Specializes: `topic/keyword` → `pr-d/option`
Content: `(#PCDATA|text)*`
Allowed in: 161 elements
Attributes:
- `keyref`

### `parml`

Specializes: `topic/dl` → `pr-d/parml`
Content: `((data|sort-as|data-about)*,plentry+)`
Allowed in: 52 elements
Attributes:
- `compact`: `yes` `no` `-dita-use-conref-target`
- `spectitle`

### `parmname`

Specializes: `topic/keyword` → `pr-d/parmname`
Content: `(#PCDATA|text)*`
Allowed in: 161 elements
Attributes:
- `keyref`

### `pd`

Specializes: `topic/dd` → `pr-d/pd`
Content: `{set-11}*`
Allowed in: `plentry`

### `plentry`

Specializes: `topic/dlentry` → `pr-d/plentry`
Content: `(pt+,pd+)`
Allowed in: `parml`

### `pt`

Specializes: `topic/dt` → `pr-d/pt`
Content: `{set-17}*`
Allowed in: `plentry`
Attributes:
- `keyref`

### `repsep`

Specializes: `topic/ph` → `pr-d/repsep`
Content: `{set-1}*`
Allowed in: `groupchoice`, `groupcomp`, `groupseq`
Attributes:
- `importance`: `optional` `required` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `sep`

Specializes: `topic/ph` → `pr-d/sep`
Content: `{set-1}*`
Allowed in: `groupchoice`, `groupcomp`, `groupseq`, `synph`
Attributes:
- `importance`: `optional` `required` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`

### `synblk`

Specializes: `topic/figgroup` → `pr-d/synblk`
Content: `(title?,(fragment|fragref|groupchoice|groupcomp|groupseq|synnote|synnoteref)*)`
Allowed in: `syntaxdiagram`

### `synnote`

Specializes: `topic/fn` → `pr-d/synnote`
Content: `{set-47}*`
Allowed in: `fragment`, `groupchoice`, `groupcomp`, `groupseq`, `synblk`, `syntaxdiagram`
Attributes:
- `callout`

### `synnoteref`

Specializes: `topic/xref` → `pr-d/synnoteref`
Content: `EMPTY`
Allowed in: `fragment`, `groupchoice`, `groupcomp`, `groupseq`, `synblk`, `syntaxdiagram`
Attributes:
- `href`

### `synph`

Specializes: `topic/ph` → `pr-d/synph`
Content: `(#PCDATA|codeph|delim|kwd|oper|option|parmname|sep|synph|text|var)*`
Allowed in: 101 elements

### `syntaxdiagram`

Specializes: `topic/fig` → `pr-d/syntaxdiagram`
Content: `(title?,(fragment|fragref|groupchoice|groupcomp|groupseq|synblk|synnote|synnoteref)*)`
Allowed in: 46 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`

### `var`

Specializes: `topic/ph` → `pr-d/var`
Content: `{set-1}*`
Allowed in: `groupchoice`, `groupcomp`, `groupseq`, `synph`
Attributes:
- `importance`: `default` `optional` `required` `-dita-use-conref-target`
- `status`: `new` `changed` `deleted` `unchanged` `-dita-use-conref-target`
