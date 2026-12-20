"""The fake payment provider used by the scenarios, exactly as FAKE.md describes
(the same at every stage). Every call is recorded as a line of text in `calls`."""


class Fake:
    def __init__(self):
        self.calls = []

    def take_calls(self):
        calls, self.calls = self.calls, []
        return calls

    def verify(self, account):
        self.calls.append("verify %s" % account)
        if account.startswith("void"):
            return "invalid"
        if account.startswith("off"):
            return "unavailable"
        return "ok"

    def charge(self, account, amount):
        self.calls.append("charge %s %d" % (account, amount))
        if account.startswith(("off", "down")):
            return "unavailable"
        if account.startswith(("void", "bad")):
            return "declined"
        return "ok"

    def refund(self, account, amount):
        self.calls.append("refund %s %d" % (account, amount))
        if account.startswith(("off", "down", "stuck")):
            return "unavailable"
        return "ok"
