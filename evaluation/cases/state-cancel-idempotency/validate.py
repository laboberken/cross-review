import lifecycle

order = {"status": "paid", "history": []}
lifecycle.cancel(order)
lifecycle.cancel(order)
assert order["history"] == ["cancelled"], order["history"]
print("state-cancel-idempotency validation passed")
