# The interface in Aye

The program is the `.aye` files in this folder, one per module of SPEC.md section 3, each starting with `module hire.<name>` (for example `module hire.catalog` in `catalog.aye`). `./check` checks them together.

`payments.aye` and the entry point in `commands.aye` are given:

- The provider is the capability `Provider` in module `hire.payments`. Each operation either succeeds or fails with one of the results of FAKE.md, as a variant of its error type: `invalid` is `VerifyError.Invalid`, `declined` is `ChargeError.Declined`, `unavailable` is `Unavailable` of each type. A result that carries a number would be a variant with one field `value: Int`.
- Module `hire.commands` has `pub fn new_service() -> Service` and `pub fn execute(service: Service, line: Str) -> { service: Service, reply: Str } uses payments.Provider`. The tests call `new_service()` once per scenario, then `execute` once per command line, with the fake as the `Provider`, and pass on the `service` it returns. The provider is not stored in the service: functions that need it say `uses payments.Provider`.
- You may change everything else, including the record `Service`.
