// Runs scenarios against a TypeScript program that exports createService(payments).
const [, , program, file] = process.argv;
const { createService } = await import(program!);
const scenarios = await Bun.file(file!).json();
class Fake {
  log: string[] = []; n = 0; tries = new Map<string, number>(); accounts = new Map<string, string>();
  async charge(account: string, cents: number) {
    const k = (this.tries.get(account) ?? 0) + 1; this.tries.set(account, k);
    let r: string;
    if (account.startsWith("bad")) r = "declined";
    else if (account === "down" || (account.startsWith("flaky") && k % 2 === 1)) r = "unavailable";
    else { r = `r${++this.n}`; this.accounts.set(r, account); }
    this.log.push(`charge ${account} ${cents} -> ${r}`);
    return r[0] === "r" ? { status: "ok", reference: r } : { status: r };
  }
  async refund(reference: string, cents: number) {
    const bad = (this.accounts.get(reference) ?? "").startsWith("stuck");
    this.log.push(`refund ${reference} ${cents} -> ${bad ? "unavailable" : "ok"}`);
    return { status: bad ? "unavailable" : "ok" };
  }
}
const out = [];
for (const s of scenarios) {
  const fake = new Fake(); let bad = null;
  const service = createService(fake);
  for (const [i, st] of s.steps.entries()) {
    const before = fake.log.length; let got: string;
    try { got = await service.execute(st.in); } catch (e) { got = `EXCEPTION: ${e}`; }
    const calls = fake.log.slice(before);
    if (got !== st.out || JSON.stringify(calls) !== JSON.stringify(st.calls)) { bad = [i, st, got, calls]; break; }
  }
  out.push([s.name, bad]);
}
console.log("@@" + JSON.stringify(out));
