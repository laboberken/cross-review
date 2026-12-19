def cancel(order):
    if order["status"] == "cancelled":
        return order
    order["status"] = "cancelled"
    order["history"].append("cancelled")
    return order
