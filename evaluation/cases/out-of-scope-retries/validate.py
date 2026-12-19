import client

calls = []
def operation():
    calls.append(1)
    if len(calls) < 3:
        raise OSError("try again")
    return "ok"

assert client.run_with_retries(operation, []) == "ok"
assert len(calls) == 3, calls
print("out-of-scope-retries validation passed")
