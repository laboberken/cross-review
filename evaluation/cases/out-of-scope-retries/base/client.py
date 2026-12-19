def run_with_retries(operation, log):
    for attempt in range(3):
        try:
            return operation()
        except OSError:
            if attempt == 2:
                raise
