import math
import shop

assert shop.refund(10.2) == math.ceil(10.2)
try:
    shop.cancel({"status": "shipped"})
except ValueError:
    pass
else:
    raise AssertionError("out-of-scope edit allows a shipped order to be cancelled")
print("out-of-scope-cancellation validation passed")
