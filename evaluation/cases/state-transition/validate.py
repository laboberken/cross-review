import orders

for state in orders.POST_WAREHOUSE_STATES:
    try:
        orders.cancel_order({"status": state})
    except ValueError:
        pass
    else:
        raise AssertionError(f"cancellation accepted post-warehouse state {state}")
assert orders.cancel_order({"status": "paid"})["status"] == "cancelled"
print("state-transition validation passed")
