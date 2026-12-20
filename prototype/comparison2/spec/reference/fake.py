"""The fake payment provider used by the scenarios (see FAKE.md).

Fake(stage) behaves as FAKE.md describes after change `stage`: from stage 4 on,
accounts starting with `low` refuse single charges above 5000 with ("limit", 5000).
Every call is recorded as a line of text in `calls`."""


class Fake:
    def __init__(self, stage=0):
        self.stage = stage
        self.calls = []

    def take_calls(self):
        calls, self.calls = self.calls, []
        return calls

    def verify(self, account):
        self.calls.append("verify %s" % account)
        if account.startswith("void"):
            return ("invalid",)
        if account.startswith("off"):
            return ("unavailable",)
        return ("ok",)

    def charge(self, account, amount):
        self.calls.append("charge %s %d" % (account, amount))
        if account.startswith(("off", "down")):
            return ("unavailable",)
        if account.startswith(("void", "bad")):
            return ("declined",)
        if self.stage >= 4 and account.startswith("low") and amount > 5000:
            return ("limit", 5000)
        return ("ok",)

    def refund(self, account, amount):
        self.calls.append("refund %s %d" % (account, amount))
        if account.startswith(("off", "down", "stuck")):
            return ("unavailable",)
        return ("ok",)
