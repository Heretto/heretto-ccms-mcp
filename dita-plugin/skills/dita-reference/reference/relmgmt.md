# Relmgmt elements

Generated from the DITA 1.3 DTDs. `{set-N}` is a named list in content-sets.md. Attributes most elements share are listed in attributes.md.

### `change-completed`

Specializes: `topic/data` → `relmgmt-d/change-completed`
Content: `(#PCDATA|text)*`
Allowed in: `change-item`
Attributes:
- `datatype`
- `name`: default `change-completed`

### `change-historylist`

Specializes: `topic/metadata` → `relmgmt-d/change-historylist`
Content: `change-item*`
Allowed in: `bookmeta`, `prolog`, `topicmeta`
Attributes:
- `datatype`

### `change-item`

Specializes: `topic/data` → `relmgmt-d/change-item`
Content: `((change-person|change-organization)*,change-revisionid?,change-request-reference?,change-started?,change-completed,change-summary*,(data|sort-as)*)`
Allowed in: `change-historylist`
Attributes:
- `datatype`
- `name`: default `change-item`

### `change-organization`

Specializes: `topic/data` → `relmgmt-d/change-organization`
Content: `(#PCDATA|text)*`
Allowed in: `change-item`
Attributes:
- `datatype`
- `name`: default `change-organization`

### `change-person`

Specializes: `topic/data` → `relmgmt-d/change-person`
Content: `(#PCDATA|text)*`
Allowed in: `change-item`
Attributes:
- `datatype`
- `name`: default `change-person`

### `change-request-id`

Specializes: `topic/data` → `relmgmt-d/change-request-id`
Content: `{set-9}*`
Allowed in: `change-request-reference`
Attributes:
- `datatype`
- `name`: default `change-request-id`

### `change-request-reference`

Specializes: `topic/data` → `relmgmt-d/change-request-reference`
Content: `(change-request-system?,change-request-id?)`
Allowed in: `change-item`
Attributes:
- `datatype`
- `name`: default `change-request-reference`

### `change-request-system`

Specializes: `topic/data` → `relmgmt-d/change-request-system`
Content: `{set-9}*`
Allowed in: `change-request-reference`
Attributes:
- `datatype`
- `name`: default `change-request-system`

### `change-revisionid`

Specializes: `topic/data` → `relmgmt-d/change-revisionid`
Content: `{set-9}*`
Allowed in: `change-item`
Attributes:
- `datatype`
- `name`: default `change-revisionid`

### `change-started`

Specializes: `topic/data` → `relmgmt-d/change-started`
Content: `(#PCDATA|text)*`
Allowed in: `change-item`
Attributes:
- `datatype`
- `name`: default `change-started`

### `change-summary`

Specializes: `topic/data` → `relmgmt-d/change-summary`
Content: `{set-9}*`
Allowed in: `change-item`
Attributes:
- `datatype`
- `name`: default `change-summary`
