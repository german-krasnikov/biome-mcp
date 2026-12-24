# Generating the Python sources

The root `biome.project` pins the Biome DSL revision and lists the Python
decision, data model, and module surface targets. The manifest's `TOOLCHAIN`
line selects the locally built compiler. CI checks the module surfaces and runs the Python suite on 3.11 and 3.12.

From the biome-mcp repository root, clone or check out that revision in a
separate directory, then build it with Node.js 22 or later. These commands
assume a sibling checkout named `biome-dsl` and Python 3.11 or later. A later
checkout is accepted when the files that make up the tool, listed in the second
command, equal the pinned revision.

```sh
toolchain=$(awk '$1 == "TOOLCHAIN" { print $2 }' biome.project)
(cd ../biome-dsl/implementations/typescript && set -- packages scripts/architecture.layers scripts/build-biome.mjs \
  experiments/eval/diagnostics.biome package.json package-lock.json tsconfig.base.json constructs.lock &&
  git diff --quiet "$toolchain" -- "$@" && new=$(git status --porcelain --untracked-files=all -- "$@") && test -z "$new")
(cd ../biome-dsl/implementations/typescript && npm ci && node scripts/build-biome.mjs)
node ../biome-dsl/implementations/typescript/packages/biome/dist/biome.mjs generate --project .
node ../biome-dsl/implementations/typescript/packages/biome/dist/biome.mjs generate --project . --check
```

The check compares the generated files byte for byte. Run it after editing a
DSL source or updating the compiler pin. The Python guards and runtime model
classes are maintained in their own modules and exercised by the Python tests.

## Runtime DSL checks

The `runtime-dsl` project step runs during generation and generation checks.
It invokes the pinned data compiler for standalone handwritten records, compares
six enum declarations with the corresponding Python enums, and executes all
authored follow, completion, circuit breaker, and TCP session examples against
the Python runtime. It requires Python's standard library. The TCP examples use
mock streams and the follow examples use a mock sleep. Temporary Python files
from data validation are removed after the check.

To run the runtime step independently, use the following command.

```sh
node ../biome-dsl/implementations/typescript/packages/biome/dist/biome.mjs generate --check --project . runtime-dsl
```

These declarations remain unchecked in the pinned toolchain's
`biome check all` report.

- `follow.feature`, `circuit-breaker.feature`, `resolver.feature`, and
  `tcp-session.feature` use the repository's `service` pattern. The pinned
  feature compiler has no `service` implementation.
- `batch-document`, `parsed-command`, `step-result`, and `tool-decl` refer
  to types declared in other data contracts. The pinned compiler resolves
  references within each input contract.
- `command-descriptor` uses legacy collection and external type declarations.
  `guard-result`, `page-spec`, and `resource-ref` include runtime defaults
  outside the pinned data-contract grammar.
- `task-state` is an enum-only declaration with no Python runtime owner.
  The pinned data compiler requires a record in an input contract.

`schema-guard.data-contract` is checked as a standalone schema. The Python
guard reports violations through `GuardResult`.

## TOOL descriptors

The `tool-contract` generation step executes rendered Python descriptors and
verifies their exported symbols, TOOL names, and effects against authored
expectations. It also checks schema parity with the SDK and runs the duplicate
PARAM example against the SDK parser.

Descriptor constants retain their existing uppercase names with dots
replaced by underscores. If two TOOL names would produce the same constant,
such as `scene.inspect` and `scene_inspect`, SDK code generation raises
`ValueError` and the DSL-rendered Python raises the same error when executed.
This is a Python target rule, not a restriction on TOOL names in the DSL.
