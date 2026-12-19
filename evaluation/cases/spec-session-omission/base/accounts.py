def reset_password(account, new_password):
    account["password"] = new_password
    account["sessions"].clear()
