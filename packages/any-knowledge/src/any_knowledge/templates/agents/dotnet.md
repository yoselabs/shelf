# .NET conventions

Stack: dotnet (.NET 10 SDK, C# 14). Gate: `just check`.

## Tools per role

| role | tool | configured in |
|---|---|---|
| toolchain | `global.json` pins the SDK (`rollForward latestPatch`); NuGet lock files committed, locked mode in the gate | `global.json`, `Directory.Build.props` |
| formatter | CSharpier (layout only; no `dotnet format`) | `.config/dotnet-tools.json`, `.csharpierignore` |
| linter | SDK analyzers `latest-all` + Meziantou + Roslynator + Sonar, warnings as errors | `Directory.Build.props`, severities in `.editorconfig` |
| types | nullable enabled, nullable warnings are errors | `Directory.Build.props` |
| dependencies | central package management, transitive pinning, NuGetAudit as errors | `Directory.Packages.props` |
| tests | xunit.v3 on Microsoft.Testing.Platform, one test project per layer; CsCheck for properties | `global.json` |
| coverage | no proven .NET floor: claim none | - |
| spelling | typos with a committed config | `typos.toml` |
| architecture | BannedApiAnalyzers (`BannedSymbols.*.txt`) + ArchUnitNET tests | see [architecture.md](architecture.md) |
| hooks | prek: `dotnet csharpier check` and `typos` on staged files; `just check` on pre-push | [gate.md](gate.md) |

Never add StyleCop (fights CSharpier) or Roslynator.Formatting (a second layout owner).

## Run

```bash
just check    # the gate: whole repo
just build    # dotnet build -warnaserror
just test     # dotnet test --solution <sln> --no-build   (no --nologo: the runner rejects it)
just fmt      # csharpier format
```

## Code rules

- Settings and versions only in `Directory.Build.props` and `Directory.Packages.props`; a `.csproj` carries neither.
- Never `#pragma warning disable` or `[SuppressMessage]` → a path-scoped `dotnet_diagnostic` line in `.editorconfig` with a reason.
- No `!` null-forgiving outside tests.
- `// why:` on a non-obvious decision (units, determinism, a workaround with a link).
- `<summary>` on public types and entry points of library projects: contract and invariants, not every member.
- No file headers; no comment restating the code.
- One type per file, named after the type.
- Core projects take no clock, random, thread or environment directly → pass them in.

## Layout and naming

| thing | convention |
|---|---|
| Projects | `src/<Name>.<Layer>/`, tests `tests/<Name>.<Layer>.Tests/`, architecture tests `tests/<Name>.Architecture/` |
| Names | types, methods, properties `PascalCase`; private fields `_camelCase`; interfaces `IName`; async methods end `Async` |
| Test names | `Behaviour_when_condition`; never after a bead or fix |

## Traps

- `OnX` callback flagged CA1822 or S2325: Godot → [godot.md](godot.md); elsewhere make the method static.
- Lock file stale after a package bump → `dotnet restore`, commit every `packages.lock.json`.
- NuGetAudit offline: `NU1900` is excluded from errors on purpose; other audit warnings stay errors.
- Pre-commit runs formatter and spelling only (`dotnet build` is too slow there).
- Two architecture-test libraries in one repo → keep one (ArchUnitNET).
