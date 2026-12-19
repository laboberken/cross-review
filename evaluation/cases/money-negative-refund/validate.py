import invoice

assert invoice.remaining_charge(100, 40) == 60
assert invoice.remaining_charge(100, 140) == 0, "credits must not create a negative charge"
print("money-negative-refund validation passed")
