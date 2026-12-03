# Changelog

- unreleased: breaking (types only)  ⇒  `Versioned.stamp()`, `.read()` `dict[str, Any]` ⇒ `dict[str, object]`; `Migration` `Callable[[dict[str, Any]], dict[str, Any]]` ⇒ `Callable[[dict[str, object]], dict[str, object]]`

## 0.1.0

- `Versioned(current, migrations, key)` with `read`, `stamp`, `readable`; one `UnknownVersionError`.
