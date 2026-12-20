"""The fake payment system described in FAKE.md."""


class FakePayments:
    def __init__(self):
        self.calls = []       # every call, in order, as text
        self.accounts = {}    # reference -> account of the charge
        self.flaky_calls = {}  # account -> number of charge calls so far

    def charge(self, account, cents):
        """Returns a reference, or "declined", or "unavailable"."""
        result = self._charge_result(account)
        self.calls.append(f"charge {account} {cents} -> {result}")
        return result

    def _charge_result(self, account):
        if account.startswith("bad"):
            return "declined"
        if account == "down":
            return "unavailable"
        if account.startswith("flaky"):
            count = self.flaky_calls.get(account, 0) + 1
            self.flaky_calls[account] = count
            if count % 2 == 1:
                return "unavailable"
        reference = f"r{len(self.accounts) + 1}"
        self.accounts[reference] = account
        return reference

    def refund(self, reference, cents):
        """Returns "ok" or "unavailable"."""
        stuck = self.accounts[reference].startswith("stuck")
        result = "unavailable" if stuck else "ok"
        self.calls.append(f"refund {reference} {cents} -> {result}")
        return result
