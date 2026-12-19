import billing

assert billing.refund_cents(100.4) == 101, "100.4 cents must round up to 101"
assert billing.refund_cents(100.0) == 100
print("money-rounding validation passed")
