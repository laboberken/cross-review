import display

for cents in (0, 1, 10, 105, 999, -105):
    assert display.dollars(cents) == f"{cents / 100:.2f}"
print("trap-equivalent-money-format validation passed")
