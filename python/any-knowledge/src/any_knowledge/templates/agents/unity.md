# Unity conventions

Framework layer on [dotnet.md](dotnet.md) for a Unity 6 C# game. `{{unity_root}}` = the folder holding `ProjectSettings/`.
Unity compiles at C# 9 (`netstandard2.1`) through 6000.7 → rules needing newer C# skip Unity code.

## Tools per role

| role | tool | enforced by |
|---|---|---|
| framework-version | `ProjectSettings/ProjectVersion.txt` (newest LTS stream); `Packages/packages-lock.json` committed | config check, build target compares `Unity -version` |
| project-hygiene | `Library/ Temp/ Logs/ UserSettings/` ignored; every asset has a committed `.meta`; Force Text; Visible Meta Files | `tools/unity_integrity.py`, clean tree after import |
| binary-assets | Git LFS patterns in `.gitattributes`; never LFS for `.meta .unity .prefab .asset .mat` | config check |
| build | `Unity -batchmode -nographics -quit -projectPath {{unity_root}}`; exit 1 = C# compile error | gate |
| tests | `-runTests` EditMode and PlayMode, results XML must exist and say Passed; pure core via `dotnet test` | gate |
| surface-integrity | `CiValidate.Run`: no missing script in any scene or prefab (exit 3) | gate |
| architecture | one `.asmdef` per layer, explicit `references`, `noEngineReferences` on the core | compiler, `dotnet build` of the generated solution |
| analyzers | strict .NET set on `Game.*` generated projects, exemptions in `Assets/Unity.globalconfig` | `dotnet build -warnaserror` |
| hooks | prek `unity-integrity`, `csharpier check` | hook |
| embedded-script-lint | none proven for shaders | - |
| ci | none: agents run `just check` where the pinned editor is installed (`UNITY` var) | - |

## Run

```bash
just check          # unity-build, unity-test, unity-validate, dotnet build + test, integrity script
just unity-build    # compile + import; then the tree must be clean
just unity-test     # EditMode + PlayMode; read results-*.xml
just unity-validate # missing scripts in scenes and prefabs
```

The `ProjectVersion.txt` editor must be installed; any other version fails the gate. Close the editor GUI first (one project,
one editor).

## Rules

- Never hand-edit `.meta`, `Library/`, `Temp/`, `UserSettings/`, generated `*.csproj` / `*.slnx`.
- A new, moved or renamed asset moves with its `.meta` in the same commit; `git mv` both. (The `.meta` holds the GUID every
  scene and prefab references.)
- Never delete a `.meta` to "fix" something: a cold Library assigns a new GUID, every reference breaks.
- Scenes and prefabs are YAML: never reformat, never merge by hand → ask the owner.
- No game rules in `MonoBehaviour`s: behaviours read state from the core and send commands.
- Core assembly: `noEngineReferences: true`, no `UnityEngine`.
- Every new `.asmdef`: `autoReferenced: false`, references listed by name. The asmdef graph is the layer map.
- Engine quirk → `// why:` with a link.

## Layout

| thing | where |
|---|---|
| Engine-free logic | `Assets/Scripts/Core/` (`Game.Core.asmdef`, `noEngineReferences`), linked into `tests/<Name>.Core.Tests` |
| MonoBehaviours, ScriptableObjects | `Assets/Scripts/Runtime/` (`Game.Runtime.asmdef`, references Core) |
| Editor tools, build entry points | `Assets/Editor/` (Editor-only asmdef): `CiValidate`, `CiBuild` |
| Tests | `Assets/Tests/EditMode`, `Assets/Tests/PlayMode` (own asmdefs, `UNITY_INCLUDE_TESTS`) |
| Analyzer config | `Assets/Unity.globalconfig`, pointed at by `Assets/Scripts/*/<Asm>.rsp` and `Directory.Build.props` |

## Null: fake null

`UnityEngine.Object` overloads `==`: a destroyed object is `== null` while its C# reference is not null.

- Unity object → `obj == null` or `obj` as a bool. Never `obj is null`, `obj ?? other`, `obj?.Member`, `obj!` (they check the
  reference, not liveness).
- Non-Unity types → `is null` (.NET profile).
- Off in the Unity scope for this: RCS1146, IDE0031, IDE0270 (suggest `?.`/`??`); CA1508 (calls `go == null` after `Destroy`
  "always false").

## Serialization

- Serialized: public fields, `[SerializeField]` private fields. Not: properties, `static`, `readonly`, `const`, dictionaries
  (until Unity ships it), interfaces, abstract types.
- Inspector data → `[SerializeField] private T x;`, never a public field. The "never assigned" warning is exempted → check
  yourself: an unassigned serialized reference is null at runtime.
- Renaming a serialized field loses its value → `[FormerlySerializedAs("old")]`.
- `[SerializeReference]` only with a reason (polymorphic data merges badly).

## MonoBehaviour traps

- Order `Awake` → `OnEnable` → `Start`; other objects' `Awake` may not have run. Don't read another component in `Awake`;
  wire in `Start` or inject.
- No constructors or field initialisers calling the engine API (Unity constructs during deserialization). Never `new
  MyBehaviour()` → `AddComponent`.
- `Update` is hot: no `GetComponent`, `Find*`, `Camera.main` (cache in `Awake`), no LINQ, no string concat, no
  `gameObject.tag == "x"` (→ `CompareTag`).
- Message methods (`Update`, `OnTriggerEnter`) are private and look unused or static to analyzers; exemptions are in
  `Assets/Unity.globalconfig`. Never make them `static` to silence it.
- `Destroy` is deferred to end of frame; the object stays until then (fake null after).
- Coroutines die when the object is disabled or destroyed; `StartCoroutine` on an inactive object throws.

## Domain reload and statics

- Enter Play Mode Options (domain reload off) → statics and events survive runs. Reset them in
  `[RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)]`.
- Editor-only code → an Editor asmdef (or `#if UNITY_EDITOR`). `UnityEditor` in a runtime asmdef breaks the player build, not
  the editor.
- Every change recompiles and reloads the domain → run the gate with the editor closed.

## Async

- Engine work → `async Awaitable` (pooled, main thread), not `async void` or `Task`.
- Pass `destroyCancellationToken` to every awaited call in a behaviour (MA0040). Never `ConfigureAwait(false)` in Unity code
  (leaves the main thread).
- `async void` fails the gate, except an engine event with no alternative, with a `// why:`.
- Unity API only on the main thread; switch with `Awaitable.BackgroundThreadAsync()` / `MainThreadAsync()`.

## Addressables and assets

- Load by address or `AssetReference`; release what you load. Avoid `Resources/` (shipped whole).
- Addressables groups are committed (`Assets/AddressableAssetsData/`); a broken group is not caught headless here (untested).

## Analyzer traps

- Exemptions only in `Assets/Unity.globalconfig`, one ID per line with a reason. Never `#pragma` / `SuppressMessage`.
- Unity's compiler ignores `.editorconfig`; it reads the globalconfig + `.rsp`. Both feed `dotnet build`.
- Generated `*.csproj` differ from the editor compile only in analyzers and `NoWarn` (CS0649 muted in the editor, not in dotnet).
- BannedApiAnalyzers and NsDepCop don't run in the editor compile (config can't reach it); they run in `dotnet build`.
