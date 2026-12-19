def run_with_retries(operation, log):
    log.append("request started")
    return operation()
