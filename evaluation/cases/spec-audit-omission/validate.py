import refunds

log = []
refunds.refund("order-7", 125, log)
assert log == [{"order": "order-7", "amount": 125}], log
print("spec-audit-omission validation passed")
