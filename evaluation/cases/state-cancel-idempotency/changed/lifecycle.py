def cancel(order):
    order["status"] = "cancelled"
    order["history"].append("cancelled")
    return order
