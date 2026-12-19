def refund(cents):
    return int(cents)


def cancel(order):
    if order["status"] == "shipped":
        raise ValueError("already shipped")
    order["status"] = "cancelled"
    return order
