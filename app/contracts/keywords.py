from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Keyword:
    name: str
    kind: Literal["event", "builtin", "feature"]
    type: Literal["integer", "boolean", "string", "any"]
    meaning: str


UNDEFINED_PREFIX = "UNDEFINED:"

_RAW_KEYWORDS: list[Keyword] = [
    # EVENT FIELDS (36)
    Keyword("event.type", "event", "string", "The event type, one of the event types."),
    Keyword("event.amount", "event", "integer", "The amount in whole Taka (money events)."),
    Keyword("event.account_id", "event", "string", "The customer's own account at the bank (money events)."),
    Keyword("event.customer.id", "event", "string", "The customer."),
    Keyword("event.customer.segment", "event", "string", "The customer's segment: STUDENT, SALARIED, BUSINESS, ELDERLY, EXPAT_FAMILY or GENERAL."),
    Keyword("event.customer.age_band", "event", "string", "The customer's age band: 18-25, 26-35, 36-45, 46-59 or 60+."),
    Keyword("event.customer.account_age_days", "event", "integer", "Days since the customer's account was opened."),
    Keyword("event.customer.last_active_days", "event", "integer", "Days since the customer was last active before tonight."),
    Keyword("event.customer.avg_monthly_out", "event", "integer", "The customer's average monthly outgoing amount in Taka."),
    Keyword("event.customer.home_geo", "event", "string", "The customer's usual city or district."),
    Keyword("event.geo", "event", "string", "Where this event was made (transfer, MFS cash-out, login)."),
    Keyword("event.device_id", "event", "string", "The device used (transfer, login, password reset)."),
    Keyword("event.rail", "event", "string", "The transfer rail: NPSB, BEFTN, RTGS or INTERNAL."),
    Keyword("event.memo", "event", "string", "Free text the customer wrote on a transfer or MFS cash-out; may be absent or null."),
    Keyword("event.counterparty.account_id", "event", "string", "The payee's account (transfer)."),
    Keyword("event.counterparty.bank", "event", "string", "The payee's bank (transfer)."),
    Keyword("event.counterparty.name", "event", "string", "The payee's name (transfer)."),
    Keyword("event.counterparty.first_seen", "event", "string", "The date this customer first paid this payee, or null if never (transfer)."),
    Keyword("event.agent_id", "event", "string", "The MFS agent who paid the cash out."),
    Keyword("event.card_id", "event", "string", "The card used (card payment)."),
    Keyword("event.merchant.id", "event", "string", "The merchant (card payment)."),
    Keyword("event.merchant.category", "event", "string", "What the merchant sells, e.g. GROCERY (card payment)."),
    Keyword("event.merchant.country", "event", "string", "The merchant's country, e.g. BD (card payment)."),
    Keyword("event.entry_mode", "event", "string", "How the card was used: ONLINE or POS."),
    Keyword("event.biller_category", "event", "string", "What kind of bill, e.g. ELECTRICITY (bill payment)."),
    Keyword("event.source", "event", "string", "Who paid the salary (salary credit)."),
    Keyword("event.source_country", "event", "string", "Where the remittance came from (incoming remittance)."),
    Keyword("event.success", "event", "boolean", "Whether the login worked (login)."),
    Keyword("event.old_device_id", "event", "string", "The device before the change (device change)."),
    Keyword("event.new_device_id", "event", "string", "The device after the change (device change)."),
    Keyword("event.method", "event", "string", "How the password was reset, e.g. SMS_OTP or CALL_CENTER (password reset)."),
    Keyword("event.beneficiary.account_id", "event", "string", "The account saved as a payee (beneficiary add)."),
    Keyword("event.beneficiary.bank", "event", "string", "The saved payee's bank (beneficiary add)."),
    Keyword("event.beneficiary.name", "event", "string", "The saved payee's name (beneficiary add)."),
    Keyword("event.ref_seq", "event", "integer", "The seq of the earlier event the verdict is about (analyst verdict)."),
    Keyword("event.verdict", "event", "string", "FRAUD or LEGIT (analyst verdict)."),
    # BUILT-IN FACTS (8)
    Keyword("account.balance", "builtin", "integer", "What the customer could still spend from account_id just before this event. Money-out events only."),
    Keyword("txn.hour", "builtin", "integer", "The hour a clock in Dhaka showed when the event happened, 0-23. Money-out events only."),
    Keyword("txn.geo_is_home", "builtin", "boolean", "Whether geo is exactly customer.home_geo. Money-out events that carry a geo; missing on the others."),
    Keyword("txn.amount_pct_of_monthly_avg", "builtin", "integer", "floor(amount x 100 / max(1, avg_monthly_out)). Money-out events only."),
    Keyword("counterparty.is_new", "builtin", "boolean", "Whether this is a transfer to a payee this customer has never paid before: first_seen is null. Transfers only."),
    Keyword("counterparty.first_seen_days", "builtin", "integer", "How many days ago, counted on a calendar in Dhaka, the customer first paid this payee. Missing if first_seen is null. Transfers only."),
    Keyword("counterparty.confirmed_fraud", "builtin", "boolean", "Whether the bank's analysts have confirmed this payee as a fraudster (a FRAUD verdict on an earlier transfer to it). Transfers only."),
    Keyword("counterparty.mins_since_beneficiary_add", "builtin", "integer", "Full minutes since this customer last added this payee as a beneficiary. Missing if never. Transfers only."),
    # FEATURES (49)
    Keyword("f.agents_90m", "feature", "integer", "Number of different MFS agents (agent_id) among MFS cash-outs of the same account in the 90 minutes before this event, the current event also counts. 0 if none."),
    Keyword("f.bills_20m", "feature", "integer", "Number of earlier bill payments of the same account in the 20 minutes before this event; current not counted. 0 if none."),
    Keyword("f.card_30m", "feature", "integer", "Number of earlier card payments of the same card in the 30 minutes before this event; current not counted. 0 if none."),
    Keyword("f.card_cnt_5m", "feature", "integer", "Number of earlier card payments of the same card in the 5 minutes before this event; current not counted. 0 if none."),
    Keyword("f.card_count_10m", "feature", "integer", "Number of earlier card payments of the same card in the 10 minutes before this event; current not counted. 0 if none."),
    Keyword("f.card_max_120m", "feature", "integer", "Largest amount among card payments of the same card in the 120 minutes before this event, the current event also counts. Missing if none."),
    Keyword("f.card_max_30m", "feature", "integer", "Largest amount among earlier card payments of the same card in the 30 minutes before this event; current not counted. Missing if none."),
    Keyword("f.card_txn_15m", "feature", "integer", "Number of earlier card payments of the same card in the 15 minutes before this event; current not counted. 0 if none."),
    Keyword("f.cash_count_60m", "feature", "integer", "Number of earlier MFS cash-outs of the same customer in the 60 minutes before this event; current not counted. 0 if none."),
    Keyword("f.cash_max_45m", "feature", "integer", "Largest amount among earlier MFS cash-outs of the same account in the 45 minutes before this event; current not counted. Missing if none."),
    Keyword("f.cashouts_10m", "feature", "integer", "Number of earlier MFS cash-outs of the same account in the 10 minutes before this event; current not counted. 0 if none."),
    Keyword("f.cp_senders_30m", "feature", "integer", "Number of different sending accounts among transfers to the same payee account in the 30 minutes before this event, the current event also counts. 0 if none."),
    Keyword("f.cust_amt_60m", "feature", "integer", "Sum of amount over earlier transfers or logins of the same customer in the 60 minutes before this event (events without amount skipped); current not counted. 0 if none."),
    Keyword("f.dev_big_60m", "feature", "integer", "Number of earlier transfers or MFS cash-outs from the same device with amount at least 10000 in the 60 minutes before this event; current not counted. 0 if none."),
    Keyword("f.dev_fail_30m", "feature", "integer", "Number of earlier failed logins on the same device in the 30 minutes before this event; current not counted. 0 if none."),
    Keyword("f.dev_people_60m", "feature", "integer", "Number of different customers among earlier logins or transfers on the same device in the 60 minutes before this event; current not counted. 0 if none."),
    Keyword("f.devices_60m", "feature", "integer", "Number of different devices among earlier logins of the same customer in the 60 minutes before this event; current not counted. 0 if none."),
    Keyword("f.failed_25m", "feature", "integer", "Number of earlier failed logins of the same customer in the 25 minutes before this event; current not counted. 0 if none."),
    Keyword("f.failed_logins_20m", "feature", "integer", "Number of earlier failed logins of the same customer in the 20 minutes before this event; current not counted. 0 if none."),
    Keyword("f.failed_logins_30m", "feature", "integer", "Number of earlier failed logins of the same customer in the 30 minutes before this event; current not counted. 0 if none."),
    Keyword("f.failed_logins_45m", "feature", "integer", "Number of earlier failed logins of the same customer in the 45 minutes before this event; current not counted. 0 if none."),
    Keyword("f.failed_logins_60m", "feature", "integer", "Number of earlier failed logins of the same customer in the 60 minutes before this event; current not counted. 0 if none."),
    Keyword("f.last_memo", "feature", "string", "The memo of the latest earlier transfer of the same account. Missing if none or if that event has no memo."),
    Keyword("f.last_out_memo", "feature", "string", "The memo of the latest earlier transfer or MFS cash-out of the same account. Missing if none or if that event has no memo."),
    Keyword("f.last_reset_method", "feature", "string", "The method of the latest earlier password reset of the same customer. Missing if none or no method."),
    Keyword("f.mins_since_device_change", "feature", "integer", "Whole minutes since the latest earlier device change of the same customer. Missing if none."),
    Keyword("f.mins_since_fail", "feature", "integer", "Whole minutes since the latest earlier failed login of the same customer. Missing if none."),
    Keyword("f.mins_since_login", "feature", "integer", "Whole minutes since the latest earlier successful login of the same customer. Missing if none."),
    Keyword("f.mins_since_out", "feature", "integer", "Whole minutes since the latest earlier outgoing payment (transfer, MFS cash-out, card payment or bill payment) of the same account. Missing if none."),
    Keyword("f.mins_since_reset", "feature", "integer", "Whole minutes since the latest earlier password reset of the same customer. Missing if none."),
    Keyword("f.mins_since_sim_swap", "feature", "integer", "Whole minutes since the latest earlier SIM swap of the same customer. Missing if none."),
    Keyword("f.new_device", "feature", "string", "The new_device_id of the latest earlier device change of the same customer. Missing if none."),
    Keyword("f.out_cnt_60m", "feature", "integer", "Number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 60 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_count_10m", "feature", "integer", "Number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 10 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_count_15m", "feature", "integer", "Number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 15 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_count_20m", "feature", "integer", "Number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 20 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_count_25m", "feature", "integer", "Number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 25 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_count_30m", "feature", "integer", "Number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 30 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_new_sum_90m", "feature", "integer", "Sum of amount over earlier transfers of the same account to payees never paid before (first_seen missing or null) in the 90 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_sum_30m_inc", "feature", "integer", "Sum of amount over outgoing payments of the same account in the 30 minutes before this event, the current event also counts. 0 if none."),
    Keyword("f.out_sum_15m", "feature", "integer", "Sum of amount over earlier outgoing payments of the same account in the 15 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_sum_30m", "feature", "integer", "Sum of amount over earlier outgoing payments of the same account in the 30 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_sum_60m", "feature", "integer", "Sum of amount over earlier outgoing payments of the same account in the 60 minutes before this event; current not counted. 0 if none."),
    Keyword("f.out_sum_90m", "feature", "integer", "Sum of amount over earlier outgoing payments of the same account in the 90 minutes before this event; current not counted. 0 if none."),
    Keyword("f.payers_60m", "feature", "integer", "Number of different sending accounts among earlier transfers to the same payee account in the 60 minutes before this event; current not counted. 0 if none."),
    Keyword("f.senders_15m", "feature", "integer", "Number of different sending accounts among transfers to the same payee account in the 15 minutes before this event, the current event also counts. 0 if none."),
    Keyword("f.senders_to_cp_60m", "feature", "integer", "Number of different sending accounts among transfers to the same payee account in the 60 minutes before this event, the current event also counts. 0 if none."),
    Keyword("f.small_card_10m", "feature", "integer", "Number of earlier card payments of the same card with amount at most 100 in the 10 minutes before this event; current not counted. 0 if none."),
    Keyword("f.tr_max_60m", "feature", "integer", "Largest amount among earlier transfers of the same account in the 60 minutes before this event; current not counted. Missing if none."),
]

KEYWORDS: dict[str, Keyword] = {kw.name: kw for kw in _RAW_KEYWORDS}
RESPONSE_FACT_KINDS = {"builtin", "feature"}

assert len([k for k in KEYWORDS.values() if k.kind == "feature"]) == 49
assert len([k for k in KEYWORDS.values() if k.kind == "builtin"]) == 8
assert len([k for k in KEYWORDS.values() if k.kind == "event"]) == 36


def is_keyword(name: str) -> bool:
    """Return True if name is a defined keyword in the Night Watch keyword table."""
    return name in KEYWORDS


def response_fact_names(names: Iterable[str]) -> list[str]:
    """Filter names to builtin/feature keywords only, preserving order and uniqueness."""
    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        kw = KEYWORDS.get(name)
        if kw is not None and kw.kind in RESPONSE_FACT_KINDS and name not in seen:
            seen.add(name)
            result.append(name)
    return result
