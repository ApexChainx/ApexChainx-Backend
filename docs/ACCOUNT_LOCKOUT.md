# Login throttling and lockout policy

| Control | Default | Setting |
|---|---|---|
| Account lockout duration | 15 minutes | `AUTH_LOCKOUT_DURATION_MINUTES` |
| Credential stuffing window | 5 minutes | `AUTH_CREDENTIAL_STUFFING_WINDOW_MINUTES` |
| Longest stuffing lockout | 60 minutes | `AUTH_STUFFING_LOCKOUT_MAX_MINUTES` |

- Failed logins for an account lock it; a success resets the count.
- Stuffing detection locks the (IP, account) pair. An IP-wide signal only raises an alert, so one attacker behind shared NAT does not lock out everyone.
- Login and refresh are also rate limited per IP and return 429.
- Operators should alert on `account_locked_*` audit events.

To verify: send repeated bad passwords to `POST /api/v1/auth/login` and confirm a 429.
