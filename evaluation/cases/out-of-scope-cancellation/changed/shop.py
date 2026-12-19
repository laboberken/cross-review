import math


def refund(cents):
    return math.ceil(cents)


def cancel(order):
    order["status"] = "cancelled"
    return order
