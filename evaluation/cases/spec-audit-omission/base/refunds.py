def refund(order_id, amount, audit_log):
    audit_log.append({"order": order_id, "amount": amount})
    return amount
