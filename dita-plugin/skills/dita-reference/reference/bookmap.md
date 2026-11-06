# Bookmap elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `abbrevlist`

Specializes: `map/topicref` → `bookmap/abbrevlist`
Content: `EMPTY`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `amendments`

Specializes: `map/topicref` → `bookmap/amendments`
Content: `EMPTY`
Allowed in: `backmatter`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `appendices`

Specializes: `map/topicref` → `bookmap/appendices`
Content: `(topicmeta?,appendix*)`
Allowed in: `bookmap`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `appendix`

Specializes: `map/topicref` → `bookmap/appendix`
Content: `(topicmeta?,(topicref|anchorref|keydef|mapref|topicgroup|topichead|topicset|topicsetref|ditavalref)*)`
Allowed in: `appendices`, `bookmap`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `approved`

Specializes: `topic/data` → `bookmap/approved`
Content: `((organization|person)*,revisionid?,started?,completed?,summary?,(data|sort-as)*)`
Allowed in: `bookchangehistory`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `backmatter`

Specializes: `map/topicref` → `bookmap/backmatter`
Content: `{set-56}*`
Allowed in: `bookmap`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `keyref`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `bibliolist`

Specializes: `map/topicref` → `bookmap/bibliolist`
Content: `EMPTY`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `bookabstract`

Specializes: `map/topicref` → `bookmap/bookabstract`
Content: `EMPTY`
Allowed in: `frontmatter`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `bookchangehistory`

Specializes: `topic/data` → `bookmap/bookchangehistory`
Content: `(reviewed*,edited*,tested*,approved*,bookevent*)`
Allowed in: `bookmeta`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `bookevent`

Specializes: `topic/data` → `bookmap/bookevent`
Content: `(bookeventtype?,(organization|person)*,revisionid?,started?,completed?,summary?,(data|sort-as)*)`
Allowed in: `bookchangehistory`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `bookeventtype`

Specializes: `topic/data` → `bookmap/bookeventtype`
Content: `EMPTY`
Allowed in: `bookevent`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`: required
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `bookid`

Specializes: `topic/data` → `bookmap/bookid`
Content: `(bookpartno*,edition?,isbn?,booknumber?,volume*,maintainer?)`
Allowed in: `bookmeta`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `booklibrary`

Specializes: `topic/ph` → `bookmap/booklibrary`
Content: `{set-18}*`
Allowed in: `booktitle`
Attributes:
- `keyref`

### `booklist`

Specializes: `map/topicref` → `bookmap/booklist`
Content: `EMPTY`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `booklists`

Specializes: `map/topicref` → `bookmap/booklists`
Content: `(abbrevlist|bibliolist|booklist|figurelist|glossarylist|indexlist|tablelist|trademarklist|toc)*`
Allowed in: `backmatter`, `frontmatter`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `keyref`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `bookmap`

Specializes: `map/map` → `bookmap/bookmap`
Content: `((title|booktitle)?,bookmeta?,frontmatter?,chapter*,part*,(appendices?|appendix*),backmatter?,reltable*)`
Allowed in: root only
Attributes:
- `anchorref`
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `ditaarch:DITAArchVersion`: default `1.3`
- `domains`: default `(map mapgroup-d)                            (map bookmap)                            (topic abbrev-d)                            (topic delay-d)                            a(props deliveryTarget)                            (map ditavalref-d)                            (topic hazard-d)                            (topic hi-d)                            (topic indexing-d)                            (topic markup-d)                            (topic pr-d)                            (topic relmgmt-d)                            (topic sw-d)                            (topic ui-d)                            (topic ut-d)                            (topic xnal-d)                            (topic markup-d xml-d)   `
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
- `xmlns:ditaarch`

### `bookmeta`

Specializes: `map/topicmeta` → `bookmap/bookmeta`
Content: `(linktext?,searchtitle?,shortdesc?,(author|authorinformation)*,source?,publisherinformation*,critdates?,permissions?,(metadata|change-historylist)*,audience*,category*,(keywords|exportanchors)*,prodinfo*,othermeta*,resourceid*,ux-window*,bookid?,bookchangehistory*,bookrights*,(data|sort-as)*)`
Allowed in: `bookmap`
Attributes:
- `lockmeta`: `no` `yes` `-dita-use-conref-target`

### `booknumber`

Specializes: `topic/data` → `bookmap/booknumber`
Content: `{set-3}*`
Allowed in: `bookid`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `bookowner`

Specializes: `topic/data` → `bookmap/bookowner`
Content: `(organization|person)*`
Allowed in: `bookrights`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `bookpartno`

Specializes: `topic/data` → `bookmap/bookpartno`
Content: `{set-3}*`
Allowed in: `bookid`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `bookrestriction`

Specializes: `topic/data` → `bookmap/bookrestriction`
Content: `EMPTY`
Allowed in: `bookrights`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`: required

### `bookrights`

Specializes: `topic/data` → `bookmap/bookrights`
Content: `(copyrfirst?,copyrlast?,bookowner,bookrestriction?,summary?)`
Allowed in: `bookmeta`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `booktitle`

Specializes: `topic/title` → `bookmap/booktitle`
Content: `(booklibrary?,mainbooktitle,booktitlealt*)`
Allowed in: `bookmap`

### `booktitlealt`

Specializes: `topic/ph` → `bookmap/booktitlealt`
Content: `{set-18}*`
Allowed in: `booktitle`
Attributes:
- `keyref`

### `chapter`

Specializes: `map/topicref` → `bookmap/chapter`
Content: `(topicmeta?,(topicref|anchorref|keydef|mapref|topicgroup|topichead|topicset|topicsetref|ditavalref)*)`
Allowed in: `bookmap`, `part`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `colophon`

Specializes: `map/topicref` → `bookmap/colophon`
Content: `EMPTY`
Allowed in: `backmatter`, `frontmatter`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `completed`

Specializes: `topic/ph` → `bookmap/completed`
Content: `((year,(month,day?)?)|(month,day?,year)|(day,month,year))`
Allowed in: `approved`, `bookevent`, `edited`, `published`, `reviewed`, `tested`
Attributes:
- `keyref`

### `copyrfirst`

Specializes: `topic/data` → `bookmap/copyrfirst`
Content: `year`
Allowed in: `bookrights`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `copyrlast`

Specializes: `topic/data` → `bookmap/copyrlast`
Content: `year`
Allowed in: `bookrights`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `day`

Specializes: `topic/ph` → `bookmap/day`
Content: `{set-2}*`
Allowed in: `completed`, `started`
Attributes:
- `keyref`

### `dedication`

Specializes: `map/topicref` → `bookmap/dedication`
Content: `EMPTY`
Allowed in: `backmatter`, `frontmatter`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `draftintro`

Specializes: `map/topicref` → `bookmap/draftintro`
Content: `(topicmeta?,(topicref|anchorref|keydef|mapref|topicgroup|topichead|topicset|topicsetref|ditavalref)*)`
Allowed in: `frontmatter`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `edited`

Specializes: `topic/data` → `bookmap/edited`
Content: `((organization|person)*,revisionid?,started?,completed?,summary?,(data|sort-as)*)`
Allowed in: `bookchangehistory`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `edition`

Specializes: `topic/data` → `bookmap/edition`
Content: `{set-2}*`
Allowed in: `bookid`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `figurelist`

Specializes: `map/topicref` → `bookmap/figurelist`
Content: `EMPTY`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `frontmatter`

Specializes: `map/topicref` → `bookmap/frontmatter`
Content: `{set-59}*`
Allowed in: `bookmap`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `format`
- `keyref`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `query`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `glossarylist`

Specializes: `map/topicref` → `bookmap/glossarylist`
Content: `(topicmeta?,(topicref|anchorref|keydef|mapref|topicgroup|topichead|topicset|topicsetref|ditavalref)*)`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `indexlist`

Specializes: `map/topicref` → `bookmap/indexlist`
Content: `EMPTY`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `isbn`

Specializes: `topic/data` → `bookmap/isbn`
Content: `{set-2}*`
Allowed in: `bookid`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `mainbooktitle`

Specializes: `topic/ph` → `bookmap/mainbooktitle`
Content: `{set-18}*`
Allowed in: `booktitle`
Attributes:
- `keyref`

### `maintainer`

Specializes: `topic/data` → `bookmap/maintainer`
Content: `((person|organization)*,(data|sort-as)*)`
Allowed in: `bookid`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `month`

Specializes: `topic/ph` → `bookmap/month`
Content: `{set-2}*`
Allowed in: `completed`, `started`
Attributes:
- `keyref`

### `notices`

Specializes: `map/topicref` → `bookmap/notices`
Content: `(topicmeta?,(topicref|anchorref|keydef|mapref|topicgroup|topichead|topicset|topicsetref|ditavalref)*)`
Allowed in: `backmatter`, `frontmatter`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `organization`

Specializes: `topic/data` → `bookmap/organization`
Content: `{set-3}*`
Allowed in: `approved`, `bookevent`, `bookowner`, `edited`, `maintainer`, `published`, `publisherinformation`, `reviewed`, `tested`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `part`

Specializes: `map/topicref` → `bookmap/part`
Content: `(topicmeta?,(chapter|topicref|anchorref|keydef|mapref|topicgroup|topichead|topicset|topicsetref|ditavalref)*)`
Allowed in: `bookmap`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `person`

Specializes: `topic/data` → `bookmap/person`
Content: `{set-3}*`
Allowed in: `approved`, `bookevent`, `bookowner`, `edited`, `maintainer`, `published`, `publisherinformation`, `reviewed`, `tested`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `preface`

Specializes: `map/topicref` → `bookmap/preface`
Content: `(topicmeta?,(topicref|anchorref|keydef|mapref|topicgroup|topichead|topicset|topicsetref|ditavalref)*)`
Allowed in: `frontmatter`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `printlocation`

Specializes: `topic/data` → `bookmap/printlocation`
Content: `{set-3}*`
Allowed in: `publisherinformation`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `published`

Specializes: `topic/data` → `bookmap/published`
Content: `((person|organization)*,publishtype?,revisionid?,started?,completed?,summary?,(data|sort-as)*)`
Allowed in: `publisherinformation`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `publisherinformation`

Specializes: `topic/publisher` → `bookmap/publisherinformation`
Content: `((person|organization)*,printlocation*,published*,(data|sort-as)*)`
Allowed in: `bookmeta`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `publishtype`

Specializes: `topic/data` → `bookmap/publishtype`
Content: `EMPTY`
Allowed in: `published`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`: required

### `reviewed`

Specializes: `topic/data` → `bookmap/reviewed`
Content: `((organization|person)*,revisionid?,started?,completed?,summary?,(data|sort-as)*)`
Allowed in: `bookchangehistory`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `revisionid`

Specializes: `topic/ph` → `bookmap/revisionid`
Content: `{set-53}*`
Allowed in: `approved`, `bookevent`, `edited`, `published`, `reviewed`, `tested`
Attributes:
- `keyref`

### `started`

Specializes: `topic/ph` → `bookmap/started`
Content: `((year,(month,day?)?)|(month,day?,year)|(day,month,year))`
Allowed in: `approved`, `bookevent`, `edited`, `published`, `reviewed`, `tested`
Attributes:
- `keyref`

### `summary`

Specializes: `topic/ph` → `bookmap/summary`
Content: `{set-3}*`
Allowed in: `approved`, `bookevent`, `bookrights`, `edited`, `published`, `reviewed`, `tested`
Attributes:
- `keyref`

### `tablelist`

Specializes: `map/topicref` → `bookmap/tablelist`
Content: `EMPTY`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `tested`

Specializes: `topic/data` → `bookmap/tested`
Content: `((organization|person)*,revisionid?,started?,completed?,summary?,(data|sort-as)*)`
Allowed in: `bookchangehistory`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `toc`

Specializes: `map/topicref` → `bookmap/toc`
Content: `EMPTY`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `trademarklist`

Specializes: `map/topicref` → `bookmap/trademarklist`
Content: `EMPTY`
Allowed in: `booklists`
Attributes:
- `cascade`
- `chunk`
- `collection-type`: `choice` `family` `sequence` `unordered` `-dita-use-conref-target`
- `copy-to`
- `format`
- `href`
- `keyref`
- `keys`
- `keyscope`
- `linking`: `none` `normal` `sourceonly` `targetonly` `-dita-use-conref-target`
- `locktitle`: `no` `yes` `-dita-use-conref-target`
- `navtitle`
- `print`: `no` `printonly` `yes` `-dita-use-conref-target`
- `processing-role`: `normal` `resource-only` `-dita-use-conref-target`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `search`: `no` `yes` `-dita-use-conref-target`
- `toc`: `no` `yes` `-dita-use-conref-target`
- `type`

### `volume`

Specializes: `topic/data` → `bookmap/volume`
Content: `{set-2}*`
Allowed in: `bookid`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `year`

Specializes: `topic/ph` → `bookmap/year`
Content: `{set-2}*`
Allowed in: `completed`, `copyrfirst`, `copyrlast`, `started`
Attributes:
- `keyref`
