"""Reference for SPEC.md with changes 1 to 6 (stage 6)."""


DAYS_TO_PAY = 7
DECLINES_TO_BLOCK = 3
PAYMENT_TRIES = 3
DAYS_TO_RETURN = 14


class Refused(Exception):
    """A command that cannot be done; the text is the reply."""


class Product:
    def __init__(self, sku, price):
        self.sku = sku
        self.price = price
        self.on_hand = 0
        self.reserved = 0

    def free(self):
        return self.on_hand - self.reserved

    def describe(self):
        return (f"stock {self.sku} on-hand {self.on_hand} "
                f"reserved {self.reserved} free {self.free()}")


class Customer:
    def __init__(self, name, account):
        self.name = name
        self.account = account
        self.declines = 0      # declined payments in a row
        self.credit = 0

    def blocked(self):
        return self.declines >= DECLINES_TO_BLOCK

    def describe(self):
        mark = " blocked" if self.blocked() else ""
        return f"customer {self.name} account {self.account}{mark}"


class Order:
    def __init__(self, number, customer, today):
        self.number = number
        self.customer = customer
        self.state = "open"
        self.changed_day = today
        self.lines = {}        # sku -> units, in the order of adding
        self.reference = None  # of the charge, if there was one
        self.paid_day = None
        self.charged = 0
        self.credit_used = 0
        self.shipped_day = None
        self.returned = {}     # sku -> units sent back
        self.refunded = 0      # successful refunds only
        self.given_back = 0    # refunds and credit, for returns

    def deadline(self):
        return self.changed_day + DAYS_TO_PAY

    def payment(self):
        parts = [f"{self.charged + self.credit_used}"]
        if self.charged > 0:
            parts.append(self.reference)
        if self.credit_used > 0:
            parts.append(f"credit {self.credit_used}")
        return " ".join(parts)


class Event:
    """A payment, a cancellation of a paid order, or a return."""

    def __init__(self, day, customer):
        self.day = day
        self.customer = customer
        self.sold = {}         # sku -> units
        self.back = {}         # sku -> units
        self.charged = 0
        self.refunded = 0
        self.credit_given = 0
        self.credit_used = 0


class Service:
    def __init__(self, payments):
        self.payments = payments
        self.today = 1
        self.products = {}
        self.customers = {}
        self.orders = {}
        self.events = []
        # command -> (what to do, kinds of its words: w = word, n = number);
        # a command can have several forms
        self.commands = {
            "day": (self.day, "n"),
            "product": (self.product, "wn"),
            "receive": (self.receive, "wn"),
            "stock": (self.stock, "w"),
            "customer": (self.customer, "ww"),
            "account": (self.account, "ww"),
            "credit": (self.credit, "w"),
            "unblock": (self.unblock, "w"),
            "order": (self.order, "w"),
            "add": (self.add, "wwn"),
            "remove": (self.remove, "ww"),
            "renew": (self.renew, "w"),
            "pay": (self.pay, "w"),
            "ship": (self.ship, "w"),
            "return": (self.return_units, "wwn"),
            "cancel": (self.cancel, "w"),
            "show": (self.show, "w"),
            "sales": (self.sales, "nn", "nnw"),
        }

    def execute(self, line):
        words = line.split()
        try:
            if not words or words[0] not in self.commands:
                raise Refused("error unknown command")
            action, *forms = self.commands[words[0]]
            for kinds in forms:
                if len(words) - 1 == len(kinds):
                    return action(*self.read_words(words[1:], kinds))
            raise Refused("error usage")
        except Refused as refused:
            return str(refused)

    # ----- helpers -----

    def read_words(self, words, kinds):
        return [self.read_number(word) if kind == "n" else word
                for word, kind in zip(words, kinds)]

    def read_number(self, word):
        if len(word) > 7 or any(c not in "0123456789" for c in word):
            raise Refused("error bad number")
        if not 1 <= int(word) <= 1000000:
            raise Refused("error bad number")
        return int(word)

    def find_product(self, sku):
        if sku not in self.products:
            raise Refused("error no such product")
        return self.products[sku]

    def find_customer(self, name):
        if name not in self.customers:
            raise Refused("error no such customer")
        return self.customers[name]

    def find_order(self, number):
        if number not in self.orders:
            raise Refused("error no such order")
        return self.orders[number]

    def need_state(self, order, *allowed):
        if order.state not in allowed:
            raise Refused(f"error order is {order.state}")

    def need_unblocked(self, customer):
        if customer.blocked():
            raise Refused("error customer is blocked")

    def release(self, order):
        for sku, units in order.lines.items():
            self.products[sku].reserved -= units

    def record(self, customer):
        event = Event(self.today, customer)
        self.events.append(event)
        return event

    # ----- payment -----

    def retry(self, call, *details):
        for _ in range(PAYMENT_TRIES):
            result = call(*details)
            if result != "unavailable":
                break
        return result

    def give_back(self, order, units, to_refund, to_credit):
        """Returns the end of the reply that tells what was given back."""
        if to_refund > 0:
            result = self.retry(self.payments.refund, order.reference, to_refund)
            if result == "unavailable":
                to_credit += to_refund
                to_refund = 0
        order.refunded += to_refund
        order.customer.credit += to_credit
        event = self.record(order.customer)
        event.back = units
        event.refunded = to_refund
        event.credit_given = to_credit
        text = ""
        if to_refund > 0:
            text += f" refunded {to_refund}"
        if to_credit > 0:
            text += f" credited {to_credit}"
        return text

    # ----- prices -----

    def goods(self, lines):
        return sum(units * self.products[sku].price
                   for sku, units in lines.items())

    def discount(self, lines):
        """Returns the amount and the kind: "bulk", "order" or "none"."""
        bulk = 0
        for sku, units in lines.items():
            if units >= 10:
                bulk += units * self.products[sku].price * 5 // 100
        goods = self.goods(lines)
        if goods >= 10000:
            by_goods = goods * 10 // 100
        elif goods >= 5000:
            by_goods = goods * 5 // 100
        else:
            by_goods = 0
        if bulk == 0 and by_goods == 0:
            return 0, "none"
        if bulk >= by_goods:
            return bulk, "bulk"
        return by_goods, "order"

    def total(self, lines):
        amount, _ = self.discount(lines)
        return self.goods(lines) - amount

    # ----- commands: stock and customers -----

    def day(self, number):
        if number < self.today:
            raise Refused("error day is in the past")
        self.today = number
        out = [f"day {number}"]
        for order in self.orders.values():
            if order.state == "open" and number > order.deadline():
                self.release(order)
                order.state = "expired"
                out.append(f"expired {order.number}")
        return "\n".join(out)

    def product(self, sku, price):
        if sku in self.products:
            raise Refused("error product exists")
        self.products[sku] = Product(sku, price)
        return f"product {sku} price {price}"

    def receive(self, sku, units):
        product = self.find_product(sku)
        product.on_hand += units
        return product.describe()

    def stock(self, sku):
        return self.find_product(sku).describe()

    def customer(self, name, account):
        if name in self.customers:
            raise Refused("error customer exists")
        self.customers[name] = Customer(name, account)
        return self.customers[name].describe()

    def account(self, name, account):
        customer = self.find_customer(name)
        customer.account = account
        return customer.describe()

    def credit(self, name):
        return f"credit {name} {self.find_customer(name).credit}"

    def unblock(self, name):
        customer = self.find_customer(name)
        if not customer.blocked():
            raise Refused("error customer is not blocked")
        customer.declines = 0
        return f"customer {name} unblocked"

    # ----- commands: orders -----

    def order(self, name):
        customer = self.find_customer(name)
        self.need_unblocked(customer)
        number = f"o{len(self.orders) + 1}"
        self.orders[number] = Order(number, customer, self.today)
        return f"order {number} open"

    def add(self, number, sku, units):
        order = self.find_order(number)
        self.need_unblocked(order.customer)
        product = self.find_product(sku)
        self.need_state(order, "open")
        if units > product.free():
            raise Refused(f"error only {product.free()} free")
        product.reserved += units
        order.lines[sku] = order.lines.get(sku, 0) + units
        order.changed_day = self.today
        return f"order {number} {sku} {order.lines[sku]} total {self.total(order.lines)}"

    def remove(self, number, sku):
        order = self.find_order(number)
        self.need_state(order, "open")
        if sku not in order.lines:
            raise Refused("error no such line")
        self.products[sku].reserved -= order.lines.pop(sku)
        order.changed_day = self.today
        return f"order {number} total {self.total(order.lines)}"

    def renew(self, number):
        order = self.find_order(number)
        self.need_unblocked(order.customer)
        self.need_state(order, "expired")
        for sku, units in order.lines.items():
            free = self.products[sku].free()
            if units > free:
                raise Refused(f"error only {free} free")
        for sku, units in order.lines.items():
            self.products[sku].reserved += units
        order.state = "open"
        order.changed_day = self.today
        return f"order {number} open"

    def pay(self, number):
        order = self.find_order(number)
        self.need_unblocked(order.customer)
        self.need_state(order, "open")
        if not order.lines:
            raise Refused("error order has no lines")
        customer = order.customer
        total = self.total(order.lines)
        credit_used = min(customer.credit, total)
        charged = total - credit_used
        if charged > 0:
            order.reference = self.charge(customer, charged)
        customer.declines = 0
        customer.credit -= credit_used
        order.charged = charged
        order.credit_used = credit_used
        order.state = "paid"
        order.paid_day = self.today
        event = self.record(customer)
        event.sold = dict(order.lines)
        event.charged = charged
        event.credit_used = credit_used
        return f"paid {number} {order.payment()}"

    def charge(self, customer, amount):
        result = self.retry(self.payments.charge, customer.account, amount)
        if result == "unavailable":
            raise Refused("error payment unavailable")
        if result == "declined":
            customer.declines += 1
            if customer.blocked():
                raise Refused("error payment declined, customer blocked")
            raise Refused("error payment declined")
        return result

    def ship(self, number):
        order = self.find_order(number)
        self.need_state(order, "paid")
        self.release(order)
        for sku, units in order.lines.items():
            self.products[sku].on_hand -= units
        order.state = "shipped"
        order.shipped_day = self.today
        return f"shipped {number}"

    def return_units(self, number, sku, units):
        order = self.find_order(number)
        self.need_state(order, "shipped")
        if self.today > order.shipped_day + DAYS_TO_RETURN:
            raise Refused("error return period is over")
        if sku not in order.lines:
            raise Refused("error no such line")
        left = order.lines[sku] - order.returned.get(sku, 0)
        if units > left:
            raise Refused(f"error only {left} left to return")
        order.returned[sku] = order.returned.get(sku, 0) + units
        self.products[sku].on_hand += units
        kept = {sku: bought - order.returned.get(sku, 0)
                for sku, bought in order.lines.items()}
        paid = order.charged + order.credit_used
        amount = max(0, paid - order.given_back - self.total(kept))
        to_refund = min(amount, order.charged - order.refunded)
        reply = f"returned {number} {sku} {units}"
        reply += self.give_back(order, {sku: units}, to_refund, amount - to_refund)
        order.given_back += amount
        if not any(kept.values()):
            order.state = "returned"
        return reply

    def cancel(self, number):
        order = self.find_order(number)
        self.need_state(order, "open", "paid")
        reply = f"cancelled {number}"
        if order.state == "paid":
            reply += self.give_back(order, dict(order.lines),
                                    order.charged, order.credit_used)
        self.release(order)
        order.state = "cancelled"
        return reply

    # ----- commands: reports -----

    def show(self, number):
        order = self.find_order(number)
        out = [f"order {number} {order.customer.name} {order.state}"]
        for sku, units in order.lines.items():
            price = self.products[sku].price
            returned = order.returned.get(sku, 0)
            mark = f" returned {returned}" if returned > 0 else ""
            out.append(f"{sku} {units} at {price} = {units * price}{mark}")
        out.append(f"goods {self.goods(order.lines)}")
        amount, kind = self.discount(order.lines)
        out.append("discount 0" if kind == "none" else f"discount {amount} {kind}")
        out.append(f"total {self.total(order.lines)}")
        if order.paid_day is not None:
            out.append(f"paid {order.payment()} day {order.paid_day}")
        if order.state == "open":
            out.append(f"deadline day {order.deadline()}")
        if order.returned:
            out.append(f"given back {order.given_back}")
        return "\n".join(out)

    def sales(self, first, last, name=None):
        if first > last:
            raise Refused("error bad range")
        if name is not None:
            self.find_customer(name)
        events = [event for event in self.events
                  if first <= event.day <= last
                  and name in (None, event.customer.name)]
        out = []
        for sku in self.products:
            sold = sum(event.sold.get(sku, 0) for event in events)
            back = sum(event.back.get(sku, 0) for event in events)
            if sold > 0 or back > 0:
                out.append(f"{sku} sold {sold} back {back}")
        charged = sum(event.charged for event in events)
        refunded = sum(event.refunded for event in events)
        out.append(f"charged {charged}")
        out.append(f"refunded {refunded}")
        out.append(f"net {charged - refunded}")
        out.append(f"credit given {sum(event.credit_given for event in events)}")
        out.append(f"credit used {sum(event.credit_used for event in events)}")
        return "\n".join(out)
