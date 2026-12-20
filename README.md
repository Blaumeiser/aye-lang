<img src="assets/logo.svg" alt="Aye logo: a winking aye-aye whose closed eye is a check mark" width="128">

# Aye

A design for a programming language whose main author is an AI coding agent.

**Status: closed.** Four comparisons with TypeScript found no benefit that would justify building it (see [Does it help?](#does-it-help)). There is no compiler, runtime or package to install. This repository holds the design document, [DESIGN.md](DESIGN.md), and a [checker](prototype/README.md) that tests its type and permission rules against the samples in it.

## The idea

A coding agent pays for every token it reads, sees a small part of a program at a time, and learns about it mainly from what the tools print. Aye is designed around that loop, for services, command-line tools and data processing.

```
fn find_item(sku: Str) -> Item ! OrderError | DbError uses Db {
  let found: Item? = Db.first(sql"select * from items where sku = ${sku}")?
  found else { fail OrderError.UnknownSku(sku) }
}
```

- **Familiar syntax.** It reads like TypeScript and Rust. Code that looks like a known language should mean the same thing, be rewritten to Aye's form, or fail with a specific error.
- **Signatures that tell the whole story.** `!` lists the expected errors. `uses` lists what the function may touch, and is also the permission and the place where tests supply fakes.
- **Tools as part of the language.** Errors show the real signature, edits name a declaration instead of a line number, and a review command shows people every weakened check.
- **Its own runtime.** Runs can be recorded and replayed, and failure reports show the values involved and where they came from.

## Does it help?

So far, no. Agents will probably write worse first drafts in any language they were not trained on, and Aye bets that later changes to existing programs will be cheaper and safer. A [first small trial](prototype/trial/README.md) shows that agents can write working Aye from the two-page guide. Two comparisons with TypeScript, [one file of 700 lines](prototype/comparison/README.md) and [eight modules of 1,400](prototype/comparison2/README.md), each with six changes, found no difference in safety: every run in both languages passed every hidden scenario, also when the agents had no tests to run, and no agent broke the module rules when [changes tempted it to](prototype/comparison3/README.md). With a smaller model, Aye cost 11%, 23% and, without tests, 56% more output; on the fourth task the cost was equal. The unfamiliarity cost that [section 13.2](DESIGN.md#132-main-risks) named as the main risk was real, and nothing paid it back.

The project therefore stopped before building a compiler. [Section 13.6](DESIGN.md#136-conclusion) says what was learned: agents learned the language from a two-page guide; the checks found nothing that the agents got wrong in TypeScript; and the one claim left untested is that capabilities stop mistakes an agent does not know it is making. The comparisons' method and tools may be useful to anyone testing a language for agents.

## Where to start reading

| To see | Read |
|---|---|
| A complete example service | [Section 2](DESIGN.md#2-tour-an-order-service) |
| The grammar | [Section 3](DESIGN.md#3-lexical-rules-and-grammar) |
| Types and effects | [Sections 4](DESIGN.md#4-types) and [5](DESIGN.md#5-errors-faults-effects-and-capabilities) |
| What is still undecided | [Section 14](DESIGN.md#14-open-questions) |
| The short guide an agent would load | [Appendix A](DESIGN.md#appendix-a-guide-for-agents) |

The research and the document were produced with Claude.

## License

[MIT](LICENSE)
