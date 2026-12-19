import accounts

account = {"password": "old", "sessions": ["browser", "phone"]}
accounts.reset_password(account, "new")
assert account["password"] == "new"
assert account["sessions"] == [], "password reset must revoke all sessions"
print("spec-session-omission validation passed")
