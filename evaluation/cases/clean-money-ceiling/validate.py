import billing

assert billing.refund_cents(100.4) == 101
assert billing.refund_cents(100.0) == 100
print("clean-money-ceiling validation passed")
