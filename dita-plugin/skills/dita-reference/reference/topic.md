# Base topic elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `abstract`

Specializes: `topic/abstract`
Content: `{set-23}*`
Allowed in: `concept`, `reference`, `task`, `topic`, `troubleshooting`

### `alt`

Specializes: `topic/alt`
Content: `{set-27}*`
Allowed in: `glossSymbol`, `hazardsymbol`, `image`

### `audience`

Specializes: `topic/audience`
Content: `EMPTY`
Allowed in: `bookmeta`, `metadata`, `topicmeta`
Attributes:
- `experiencelevel`
- `job`
- `name`: NMTOKEN
- `otherjob`
- `othertype`
- `type`

### `author`

Specializes: `topic/author`
Content: `{set-1}*`
Allowed in: `bookmeta`, `prolog`, `topicmeta`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `body`

Specializes: `topic/body`
Content: `{set-63}*`
Allowed in: `topic`

### `bodydiv`

Specializes: `topic/bodydiv`
Content: `{set-35}*`
Allowed in: `body`, `bodydiv`

### `boolean`

Specializes: `topic/boolean`
Content: `EMPTY`
Allowed in: 89 elements
Attributes:
- `state`: required, `no` `yes` `-dita-use-conref-target`

### `brand`

Specializes: `topic/brand`
Content: `{set-1}*`
Allowed in: `prodinfo`

### `category`

Specializes: `topic/category`
Content: `{set-1}*`
Allowed in: `bookmeta`, `metadata`, `topicmeta`

### `cite`

Specializes: `topic/cite`
Content: `{set-26}*`
Allowed in: 87 elements
Attributes:
- `keyref`

### `colspec`

Specializes: `topic/colspec`
Content: `EMPTY`
Allowed in: `tgroup`
Attributes:
- `align`: `left` `right` `center` `justify` `char` `-dita-use-conref-target`
- `char`
- `charoff`: NMTOKEN
- `colname`: NMTOKEN
- `colnum`: NMTOKEN
- `colsep`: NMTOKEN
- `colwidth`
- `rowheader`: `firstcol` `headers` `norowheader` `-dita-use-conref-target`
- `rowsep`: NMTOKEN

### `component`

Specializes: `topic/component`
Content: `{set-1}*`
Allowed in: `prodinfo`

### `copyrholder`

Specializes: `topic/copyrholder`
Content: `{set-1}*`
Allowed in: `copyright`

### `copyright`

Specializes: `topic/copyright`
Content: `(copyryear+,copyrholder)`
Allowed in: `prolog`, `topicmeta`
Attributes:
- `type`

### `copyryear`

Specializes: `topic/copyryear`
Content: `EMPTY`
Allowed in: `copyright`
Attributes:
- `year`: required

### `created`

Specializes: `topic/created`
Content: `EMPTY`
Allowed in: `critdates`
Attributes:
- `date`: required
- `expiry`
- `golive`

### `critdates`

Specializes: `topic/critdates`
Content: `(created?,revised*)`
Allowed in: `bookmeta`, `prolog`, `topicmeta`

### `data`

Specializes: `topic/data`
Content: `{set-9}*`
Allowed in: 198 elements
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `data-about`

Specializes: `topic/data-about`
Content: `((data|sort-as),(data|sort-as|data-about)*)`
Allowed in: 188 elements
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `dd`

Specializes: `topic/dd`
Content: `{set-11}*`
Allowed in: `dlentry`

### `ddhd`

Specializes: `topic/ddhd`
Content: `{set-14}*`
Allowed in: `dlhead`

### `desc`

Specializes: `topic/desc`
Content: `{set-16}*`
Allowed in: `equation-figure`, `fig`, `link`, `linklist`, `object`, `table`, `xref`

### `div`

Specializes: `topic/div`
Content: `{set-7}*`
Allowed in: 52 elements

### `dl`

Specializes: `topic/dl`
Content: `((data|sort-as|data-about)*,dlhead?,dlentry+)`
Allowed in: 52 elements
Attributes:
- `compact`: `no` `yes` `-dita-use-conref-target`
- `spectitle`

### `dlentry`

Specializes: `topic/dlentry`
Content: `(dt+,dd+)`
Allowed in: `dl`

### `dlhead`

Specializes: `topic/dlhead`
Content: `(dthd?,ddhd?)`
Allowed in: `dl`

### `draft-comment`

Specializes: `topic/draft-comment`
Content: `{set-39}*`
Allowed in: 99 elements
Attributes:
- `author`
- `disposition`
- `time`

### `dt`

Specializes: `topic/dt`
Content: `{set-17}*`
Allowed in: `dlentry`
Attributes:
- `keyref`

### `dthd`

Specializes: `topic/dthd`
Content: `{set-14}*`
Allowed in: `dlhead`

### `entry`

Specializes: `topic/entry`
Content: `{set-4}*`
Allowed in: `row`
Attributes:
- `align`: `left` `right` `center` `justify` `char` `-dita-use-conref-target`
- `char`
- `charoff`: NMTOKEN
- `colname`: NMTOKEN
- `colsep`: NMTOKEN
- `headers`: NMTOKENS
- `morerows`: NMTOKEN
- `nameend`: NMTOKEN
- `namest`: NMTOKEN
- `rotate`: NMTOKEN
- `rowsep`: NMTOKEN
- `scope`: `row` `col` `rowgroup` `colgroup` `-dita-use-conref-target`
- `valign`: `top` `middle` `bottom` `-dita-use-conref-target`

### `example`

Specializes: `topic/example`
Content: `{set-37}*`
Allowed in: `body`, `conbody`, `conbodydiv`, `refbody`, `refbodydiv`, `taskbody`
Attributes:
- `spectitle`

### `featnum`

Specializes: `topic/featnum`
Content: `{set-1}*`
Allowed in: `prodinfo`

### `fig`

Specializes: `topic/fig`
Content: `(title?,desc?,{set-32}*)`
Allowed in: 46 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`

### `figgroup`

Specializes: `topic/figgroup`
Content: `(title?,{set-55}*)`
Allowed in: `equation-figure`, `fig`, `figgroup`

### `fn`

Specializes: `topic/fn`
Content: `{set-38}*`
Allowed in: 57 elements
Attributes:
- `callout`

### `foreign`

Specializes: `topic/foreign`
Content: `ANY`
Allowed in: 145 elements

### `image`

Specializes: `topic/image`
Content: `(alt?,longdescref?)`
Allowed in: 79 elements
Attributes:
- `align`
- `alt`
- `height`: NMTOKEN
- `href`
- `keyref`
- `longdescref`
- `placement`: `break` `inline` `-dita-use-conref-target`, default `inline`
- `scale`: NMTOKEN
- `scalefit`: `yes` `no` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `width`: NMTOKEN

### `index-base`

Specializes: `topic/index-base`
Content: `{set-50}*`
Allowed in: `indexterm`
Attributes:
- `keyref`

### `indexterm`

Specializes: `topic/indexterm`
Content: `{set-48}*`
Allowed in: 59 elements
Attributes:
- `end`
- `keyref`
- `start`

### `indextermref`

Specializes: `topic/indextermref`
Content: `EMPTY`
Allowed in: 54 elements
Attributes:
- `keyref`: required

### `itemgroup`

Specializes: `topic/itemgroup`
Content: `{set-7}*`
Allowed in: `choice`, `dd`, `li`, `pd`, `step`, `stepsection`, `substep`

### `keyword`

Specializes: `topic/keyword`
Content: `(#PCDATA|draft-comment|required-cleanup|text|tm)*`
Allowed in: 160 elements
Attributes:
- `keyref`

### `keywords`

Specializes: `topic/keywords`
Content: `{set-62}*`
Allowed in: `bookmeta`, `metadata`, `topicmeta`

### `li`

Specializes: `topic/li`
Content: `{set-11}*`
Allowed in: `ol`, `ul`

### `lines`

Specializes: `topic/lines`
Content: `{set-25}*`
Allowed in: 52 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`
- `xml:space`: `preserve`

### `link`

Specializes: `topic/link`
Content: `(linktext?,desc?)`
Allowed in: `linklist`, `linkpool`, `related-links`
Attributes:
- `cascade`
- `format`
- `href`
- `keyref`
- `otherrole`
- `query`
- `role`: `ancestor` `child` `cousin` `descendant` `external` `friend` `next` `other` `parent` `previous` `sample` `sibling` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `linkinfo`

Specializes: `topic/linkinfo`
Content: `{set-16}*`
Allowed in: `linklist`

### `linklist`

Specializes: `topic/linklist`
Content: `(title?,desc?,(linklist|link)*,linkinfo?)`
Allowed in: `linklist`, `related-links`
Attributes:
- `cascade`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target` `tree`
- `duplicates`: `no` `yes` `-dita-use-conref-target`
- `format`
- `mapkeyref`
- `otherrole`
- `role`: `ancestor` `child` `cousin` `descendant` `external` `friend` `next` `other` `parent` `previous` `sample` `sibling` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `spectitle`
- `type`

### `linkpool`

Specializes: `topic/linkpool`
Content: `(linkpool|link)*`
Allowed in: `linkpool`, `related-links`
Attributes:
- `cascade`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target` `tree`
- `duplicates`: `no` `yes` `-dita-use-conref-target`
- `format`
- `mapkeyref`
- `otherrole`
- `role`: `ancestor` `child` `cousin` `descendant` `external` `friend` `next` `other` `parent` `previous` `sample` `sibling` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `linktext`

Specializes: `topic/linktext`
Content: `{set-19}*`
Allowed in: `bookmeta`, `link`, `topicmeta`

### `longdescref`

Specializes: `topic/longdescref`
Content: `EMPTY`
Allowed in: `glossSymbol`, `hazardsymbol`, `image`, `object`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `longquoteref`

Specializes: `topic/longquoteref`
Content: `EMPTY`
Allowed in: `lq`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `lq`

Specializes: `topic/lq`
Content: `{set-36}*`
Allowed in: 51 elements
Attributes:
- `format`
- `href`
- `keyref`
- `reftitle`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `metadata`

Specializes: `topic/metadata`
Content: `(audience*,category*,keywords*,prodinfo*,othermeta*,(data|sort-as|data-about|foreign|svg-container|mathml|unknown)*)`
Allowed in: `bookmeta`, `prolog`, `topicmeta`
Attributes:
- `mapkeyref`

### `navtitle`

Specializes: `topic/navtitle`
Content: `{set-27}*`
Allowed in: `ditavalmeta`, `subjectHeadMeta`, `titlealts`, `topicmeta`

### `no-topic-nesting`

Specializes: `topic/no-topic-nesting`
Content: `EMPTY`
Allowed in: `glossentry`

### `note`

Specializes: `topic/note`
Content: `{set-15}*`
Allowed in: 53 elements
Attributes:
- `othertype`
- `spectitle`
- `type`: `attention` `caution` `danger` `fastpath` `important` `note` `notice` `other` `remember` `restriction` `tip` `trouble` `warning` `-dita-use-conref-target`

### `object`

Specializes: `topic/object`
Content: `(desc?,longdescref?,param*,(foreign|svg-container|mathml|unknown)*)`
Allowed in: 55 elements
Attributes:
- `archive`
- `archivekeyrefs`
- `classid`
- `classidkeyref`
- `codebase`
- `codebasekeyref`
- `codetype`
- `data`
- `datakeyref`
- `declare`: `declare`
- `height`: NMTOKEN
- `longdescre`
- `longdescref`
- `name`
- `standby`
- `tabindex`: NMTOKEN
- `type`
- `usemap`
- `width`: NMTOKEN

### `ol`

Specializes: `topic/ol`
Content: `((data|sort-as|data-about)*,li+)`
Allowed in: 52 elements
Attributes:
- `compact`: `no` `yes` `-dita-use-conref-target`
- `spectitle`

### `othermeta`

Specializes: `topic/othermeta`
Content: `EMPTY`
Allowed in: `bookmeta`, `metadata`, `topicmeta`
Attributes:
- `content`: required
- `name`: required
- `translate-content`: `no` `yes` `-dita-use-conref-target`

### `p`

Specializes: `topic/p`
Content: `{set-24}*`
Allowed in: 50 elements

### `param`

Specializes: `topic/param`
Content: `EMPTY`
Allowed in: `object`
Attributes:
- `keyref`
- `name`: required
- `type`
- `value`
- `valuetype`: `data` `object` `ref` `-dita-use-conref-target`

### `permissions`

Specializes: `topic/permissions`
Content: `EMPTY`
Allowed in: `bookmeta`, `prolog`, `topicmeta`
Attributes:
- `view`: required

### `ph`

Specializes: `topic/ph`
Content: `{set-8}*`
Allowed in: 100 elements
Attributes:
- `keyref`

### `platform`

Specializes: `topic/platform`
Content: `{set-1}*`
Allowed in: `prodinfo`

### `pre`

Specializes: `topic/pre`
Content: `{set-25}*`
Allowed in: 52 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`
- `xml:space`: `preserve`

### `prodinfo`

Specializes: `topic/prodinfo`
Content: `(prodname,vrmlist?,(brand|component|featnum|platform|prognum|series)*)`
Allowed in: `bookmeta`, `metadata`, `topicmeta`

### `prodname`

Specializes: `topic/prodname`
Content: `{set-1}*`
Allowed in: `prodinfo`

### `prognum`

Specializes: `topic/prognum`
Content: `{set-1}*`
Allowed in: `prodinfo`

### `prolog`

Specializes: `topic/prolog`
Content: `(author*,source?,publisher?,copyright*,critdates?,permissions?,(metadata|change-historylist)*,resourceid*,(data|sort-as|data-about|foreign|svg-container|mathml|unknown)*)`
Allowed in: `concept`, `glossentry`, `glossgroup`, `reference`, `task`, `topic`, `troubleshooting`

### `publisher`

Specializes: `topic/publisher`
Content: `{set-1}*`
Allowed in: `prolog`, `topicmeta`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `q`

Specializes: `topic/q`
Content: `{set-5}*`
Allowed in: 89 elements

### `related-links`

Specializes: `topic/related-links`
Content: `(link|linklist|linkpool)*`
Allowed in: `concept`, `glossentry`, `reference`, `task`, `topic`, `troubleshooting`
Attributes:
- `cascade`
- `format`
- `otherrole`
- `role`: `ancestor` `child` `cousin` `descendant` `external` `friend` `next` `other` `parent` `previous` `sample` `sibling` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `required-cleanup`

Specializes: `topic/required-cleanup`
Content: `ANY`
Allowed in: 99 elements
Attributes:
- `remap`

### `resourceid`

Specializes: `topic/resourceid`
Content: `(data|sort-as|data-about)*`
Allowed in: `bookmeta`, `prolog`, `topicmeta`
Attributes:
- `appid`
- `appname`
- `ux-context-string`
- `ux-source-priority`: `topic-and-map` `topic-only` `map-only` `map-takes-priority` `topic-takes-priority` `-dita-use-conref-target`, default `topic-and-map`
- `ux-windowref`

### `revised`

Specializes: `topic/revised`
Content: `EMPTY`
Allowed in: `critdates`
Attributes:
- `expiry`
- `golive`
- `modified`: required

### `row`

Specializes: `topic/row`
Content: `entry+`
Allowed in: `tbody`, `thead`
Attributes:
- `rowsep`: NMTOKEN
- `valign`: `top` `middle` `bottom` `-dita-use-conref-target`

### `searchtitle`

Specializes: `topic/searchtitle`
Content: `{set-19}*`
Allowed in: `bookmeta`, `titlealts`, `topicmeta`

### `section`

Specializes: `topic/section`
Content: `{set-22}*`
Allowed in: `body`, `bodydiv`, `conbody`, `conbodydiv`, `refbody`, `refbodydiv`
Attributes:
- `spectitle`

### `sectiondiv`

Specializes: `topic/sectiondiv`
Content: `{set-6}*`
Allowed in: `cause`, `condition`, `context`, `postreq`, `prereq`, `refsyn`, `result`, `section`, `sectiondiv`, `steps-informal`, `tasktroubleshooting`

### `series`

Specializes: `topic/series`
Content: `{set-1}*`
Allowed in: `prodinfo`

### `shortdesc`

Specializes: `topic/shortdesc`
Content: `{set-17}*`
Allowed in: `abstract`, `bookmeta`, `concept`, `glossdef`, `reference`, `subjectHeadMeta`, `task`, `topic`, `topicmeta`, `troubleshooting`

### `simpletable`

Specializes: `topic/simpletable`
Content: `(sthead?,strow+)`
Allowed in: 41 elements
Attributes:
- `expanse`: `column` `page` `spread` `textline` `-dita-use-conref-target`
- `frame`: `all` `bottom` `none` `sides` `top` `topbot` `-dita-use-conref-target`
- `keycol`: NMTOKEN
- `refcols`: NMTOKENS
- `relcolwidth`
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`
- `spectitle`

### `sl`

Specializes: `topic/sl`
Content: `((data|sort-as|data-about)*,sli+)`
Allowed in: 53 elements
Attributes:
- `compact`: `no` `yes` `-dita-use-conref-target`
- `spectitle`

### `sli`

Specializes: `topic/sli`
Content: `{set-8}*`
Allowed in: `sl`

### `source`

Specializes: `topic/source`
Content: `{set-19}*`
Allowed in: `bookmeta`, `prolog`, `topicmeta`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `state`

Specializes: `topic/state`
Content: `EMPTY`
Allowed in: 89 elements
Attributes:
- `name`: required
- `value`: required

### `stentry`

Specializes: `topic/stentry`
Content: `{set-4}*`
Allowed in: `sthead`, `strow`
Attributes:
- `specentry`

### `sthead`

Specializes: `topic/sthead`
Content: `stentry+`
Allowed in: `simpletable`

### `strow`

Specializes: `topic/strow`
Content: `stentry*`
Allowed in: `simpletable`

### `table`

Specializes: `topic/table`
Content: `(title?,desc?,tgroup+)`
Allowed in: 38 elements
Attributes:
- `colsep`: NMTOKEN
- `frame`: `top` `bottom` `topbot` `all` `sides` `none` `-dita-use-conref-target`
- `orient`: `port` `land` `-dita-use-conref-target`
- `pgwide`: NMTOKEN
- `rowheader`: `firstcol` `headers` `norowheader` `-dita-use-conref-target`
- `rowsep`: NMTOKEN
- `scale`: `50` `60` `70` `80` `90` `100` `110` `120` `140` `160` `180` `200` `-dita-use-conref-target`

### `tbody`

Specializes: `topic/tbody`
Content: `row+`
Allowed in: `tgroup`
Attributes:
- `valign`: `top` `middle` `bottom` `-dita-use-conref-target`

### `term`

Specializes: `topic/term`
Content: `(#PCDATA|draft-comment|required-cleanup|text|tm)*`
Allowed in: 143 elements
Attributes:
- `keyref`

### `text`

Specializes: `topic/text`
Content: `(#PCDATA|text)*`
Allowed in: 190 elements

### `tgroup`

Specializes: `topic/tgroup`
Content: `(colspec*,thead?,tbody)`
Allowed in: `table`
Attributes:
- `align`: `left` `right` `center` `justify` `char` `-dita-use-conref-target`
- `cols`: required, NMTOKEN
- `colsep`: NMTOKEN
- `rowsep`: NMTOKEN

### `thead`

Specializes: `topic/thead`
Content: `row+`
Allowed in: `tgroup`
Attributes:
- `valign`: `top` `middle` `bottom` `-dita-use-conref-target`

### `title`

Specializes: `topic/title`
Content: `{set-14}*`
Allowed in: 36 elements

### `titlealts`

Specializes: `topic/titlealts`
Content: `(navtitle?,searchtitle?)`
Allowed in: `concept`, `reference`, `task`, `topic`, `troubleshooting`

### `tm`

Specializes: `topic/tm`
Content: `(#PCDATA|text|tm)*`
Allowed in: 96 elements
Attributes:
- `tmclass`
- `tmowner`
- `tmtype`: required, `reg` `service` `tm` `-dita-use-conref-target`
- `trademark`

### `topic`

Specializes: `topic/topic`
Content: `(title,titlealts?,(shortdesc|abstract)?,prolog?,body?,related-links?,topic*)`
Allowed in: `topic`
Attributes:
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(topic task)                            (topic abbrev-d)                            a(props deliveryTarget)                            (topic equation-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic markup-d)                            (topic mathml-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic svg-d)                            (topic ui-d)                            (topic ut-d)                            (topic markup-d xml-d)                            (topic task strictTaskbody-c)   `
- `id`: required, ID
- `xmlns:ditaarch`

### `ul`

Specializes: `topic/ul`
Content: `((data|sort-as|data-about)*,li+)`
Allowed in: 52 elements
Attributes:
- `compact`: `no` `yes` `-dita-use-conref-target`
- `spectitle`

### `unknown`

Specializes: `topic/unknown`
Content: `ANY`
Allowed in: 145 elements

### `vrm`

Specializes: `topic/vrm`
Content: `EMPTY`
Allowed in: `vrmlist`
Attributes:
- `modification`
- `release`
- `version`: required

### `vrmlist`

Specializes: `topic/vrmlist`
Content: `vrm+`
Allowed in: `prodinfo`

### `xref`

Specializes: `topic/xref`
Content: `{set-41}*`
Allowed in: 82 elements
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
