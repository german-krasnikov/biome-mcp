# Generating the Python sources

The root `biome.project` pins the Biome DSL revision and lists the Python
decision, data model, and module surface targets. The manifest's `TOOLCHAIN`
line selects the locally built compiler. CI checks the module surfaces and runs the Python suite on 3.11 and 3.12.

From the biome-mcp repository root, clone or check out that revision in a
separate directory, then build it with Node.js 22 or later. These commands
assume a sibling checkout named `biome-dsl` and Python 3.11 or later.

```sh
toolchain=$(awk '$1 == "TOOLCHAIN" { print $2 }' biome.project)
test "$(git -C ../biome-dsl rev-parse HEAD)" = "$toolchain"
(cd ../biome-dsl/implementations/typescript && npm ci && node scripts/build-biome.mjs)
node ../biome-dsl/implementations/typescript/packages/biome/dist/biome.mjs generate --project .
node ../biome-dsl/implementations/typescript/packages/biome/dist/biome.mjs generate --project . --check
```

The check compares the generated files byte for byte. Run it after editing a
DSL source or updating the compiler pin. The Python guards and runtime model
classes are maintained in their own modules and exercised by the Python tests.
