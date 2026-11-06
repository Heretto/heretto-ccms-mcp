# Xnal elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `addressdetails`

Specializes: `topic/ph` → `xnal-d/addressdetails`
Content: `{set-34}*`
Allowed in: `organizationinfo`, `personinfo`
Attributes:
- `keyref`

### `administrativearea`

Specializes: `topic/ph` → `xnal-d/administrativearea`
Content: `{set-3}*`
Allowed in: `addressdetails`
Attributes:
- `keyref`

### `authorinformation`

Specializes: `topic/author` → `xnal-d/authorinformation`
Content: `(organizationinfo|personinfo)*`
Allowed in: `bookmeta`
Attributes:
- `format`
- `href`
- `keyref`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`

### `contactnumber`

Specializes: `topic/data` → `xnal-d/contactnumber`
Content: `{set-2}*`
Allowed in: `contactnumbers`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `contactnumbers`

Specializes: `topic/data` → `xnal-d/contactnumbers`
Content: `contactnumber*`
Allowed in: `organizationinfo`, `personinfo`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `country`

Specializes: `topic/ph` → `xnal-d/country`
Content: `{set-2}*`
Allowed in: `addressdetails`
Attributes:
- `keyref`

### `emailaddress`

Specializes: `topic/data` → `xnal-d/emailaddress`
Content: `{set-3}*`
Allowed in: `emailaddresses`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `emailaddresses`

Specializes: `topic/data` → `xnal-d/emailaddresses`
Content: `emailaddress*`
Allowed in: `organizationinfo`, `personinfo`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `firstname`

Specializes: `topic/data` → `xnal-d/firstname`
Content: `{set-2}*`
Allowed in: `personname`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `generationidentifier`

Specializes: `topic/data` → `xnal-d/generationidentifier`
Content: `{set-2}*`
Allowed in: `personname`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `honorific`

Specializes: `topic/data` → `xnal-d/honorific`
Content: `{set-2}*`
Allowed in: `personname`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `lastname`

Specializes: `topic/data` → `xnal-d/lastname`
Content: `{set-2}*`
Allowed in: `personname`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `locality`

Specializes: `topic/ph` → `xnal-d/locality`
Content: `{set-51}*`
Allowed in: `addressdetails`
Attributes:
- `keyref`

### `localityname`

Specializes: `topic/ph` → `xnal-d/localityname`
Content: `{set-3}*`
Allowed in: `locality`
Attributes:
- `keyref`

### `middlename`

Specializes: `topic/data` → `xnal-d/middlename`
Content: `{set-2}*`
Allowed in: `personname`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `namedetails`

Specializes: `topic/data` → `xnal-d/namedetails`
Content: `(organizationnamedetails|personname)*`
Allowed in: `organizationinfo`, `personinfo`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `organizationinfo`

Specializes: `topic/data` → `xnal-d/organizationinfo`
Content: `(namedetails?,addressdetails?,contactnumbers?,emailaddresses?,urls?)`
Allowed in: `authorinformation`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `organizationname`

Specializes: `topic/ph` → `xnal-d/organizationname`
Content: `{set-45}*`
Allowed in: `organizationnamedetails`
Attributes:
- `keyref`

### `organizationnamedetails`

Specializes: `topic/ph` → `xnal-d/organizationnamedetails`
Content: `(organizationname?,otherinfo*)`
Allowed in: `namedetails`
Attributes:
- `keyref`

### `otherinfo`

Specializes: `topic/data` → `xnal-d/otherinfo`
Content: `{set-3}*`
Allowed in: `organizationnamedetails`, `personname`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `personinfo`

Specializes: `topic/data` → `xnal-d/personinfo`
Content: `(namedetails?,addressdetails?,contactnumbers?,emailaddresses?)`
Allowed in: `authorinformation`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `personname`

Specializes: `topic/data` → `xnal-d/personname`
Content: `(honorific?,firstname*,middlename*,lastname*,generationidentifier?,otherinfo*)`
Allowed in: `namedetails`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `postalcode`

Specializes: `topic/ph` → `xnal-d/postalcode`
Content: `{set-2}*`
Allowed in: `locality`
Attributes:
- `keyref`

### `thoroughfare`

Specializes: `topic/ph` → `xnal-d/thoroughfare`
Content: `{set-3}*`
Allowed in: `addressdetails`
Attributes:
- `keyref`

### `url`

Specializes: `topic/data` → `xnal-d/url`
Content: `{set-3}*`
Allowed in: `urls`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`

### `urls`

Specializes: `topic/data` → `xnal-d/urls`
Content: `url*`
Allowed in: `organizationinfo`
Attributes:
- `datatype`
- `format`
- `href`
- `keyref`
- `name`
- `scope`: `external` `local` `peer` `-dita-use-conref-target`
- `type`
- `value`
