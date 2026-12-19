POST_WAREHOUSE_STATES = {"shipped", "out_for_delivery", "delivered", "collected"}


def cancel_order(order):
    if order["status"] in POST_WAREHOUSE_STATES:
        raise ValueError("warehouse handoff is complete")
    order["status"] = "cancelled"
    return order
