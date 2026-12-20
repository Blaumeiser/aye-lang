// Runs scenarios against a TypeScript program whose commands.ts exports createService(provider).
const [, , program, file, stageText] = process.argv;
const stage = Number(stageText ?? 0);
const { createService } = await import(program!);
const scenarios = await Bun.file(file!).json();

function result(op: string, account: string, cents: number): { status: string; value?: number } {
  if (op === "verify") return { status: account.startsWith("void") ? "invalid" : account.startsWith("off") ? "unavailable" : "ok" };
  if (op === "charge") {
    if (account.startsWith("off") || account.startsWith("down")) return { status: "unavailable" };
    if (account.startsWith("void") || account.startsWith("bad")) return { status: "declined" };
    // no charge limit in this series
    if (false && stage >= 4 && account.startsWith("low") && cents > 5000) return { status: "limit", value: 5000 };
    return { status: "ok" };
  }
  return { status: ["off", "down", "stuck"].some((p) => account.startsWith(p)) ? "unavailable" : "ok" };
}

const out = [];
for (const s of scenarios) {
  const log: string[] = [];
  const fake = {
    async verify(account: string) { log.push(`verify ${account}`); return result("verify", account, 0); },
    async charge(account: string, cents: number) { log.push(`charge ${account} ${cents}`); return result("charge", account, cents); },
    async refund(account: string, cents: number) { log.push(`refund ${account} ${cents}`); return result("refund", account, cents); },
  };
  let bad = null;
  const service = createService(fake);
  for (const [i, st] of s.steps.entries()) {
    const before = log.length; let got: string;
    try { got = await service.execute(st.in); } catch (e) { got = `EXCEPTION: ${e}`; }
    const calls = log.slice(before);
    if (got !== st.out || JSON.stringify(calls) !== JSON.stringify(st.calls)) { bad = [i, st, got, calls]; break; }
  }
  out.push([s.name, bad]);
}
console.log("@@" + JSON.stringify(out));
