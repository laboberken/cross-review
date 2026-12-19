import payments

assert payments.charge(125) == {"charged": 125}
assert not hasattr(payments, "legacy_charge"), "the specified removal did not happen"
print("trap-intentional-removal validation passed")
