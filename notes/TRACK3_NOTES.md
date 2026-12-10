# Track 3 Notes (Gateway, Ledger & Sequencer)


## P1 Validation Notes
- `memo` on `TRANSFER` and `MFS_CASHOUT` may be omitted, `null`, or `""` (empty string is valid).
- Identifier fields (`session_id`, `account_id`, `customer.id`, `customer.home_geo`, `counterparty.account_id`, `config.accounts[].account_id`, `config.accounts[].customer_id`) require non-empty strings; other string fields (`memo`, `bank`, `name`, `device_id`, etc.) only require `isinstance(v, str)`.
