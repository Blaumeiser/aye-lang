# The interface in TypeScript

The program is the `.ts` files in this folder, one per module of SPEC.md section 3 (for example `catalog.ts`), importing each other with relative paths such as `import { ... } from "./catalog.ts"`. `./check` compiles them together in strict mode.

`payments.ts` and the entry point in `commands.ts` are given:

- The provider is the interface `Provider` in `payments.ts`. Each operation returns a promise of an object whose `status` is one of the results of FAKE.md: `{ status: "ok" }`, `{ status: "declined" }` and so on. A result that carries a number would carry it as `value`: `{ status: "x", value: 5 }`.
- `commands.ts` exports `createService(provider: Provider): Service`, where `Service` has `execute(line: string): Promise<string>`. The tests call `createService` once per scenario with the fake, then `execute` once per command line.
- You may change everything else.
