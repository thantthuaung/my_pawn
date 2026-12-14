# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Every piece of text shown on screen, in one place.

Plain text is a constant. Text with values in it is a template for
str.format, or a small function when it needs a choice (e.g. 1 month / 2 months).
The wording follows the approved mockups in design/mockup/.

The texts are written in English here; the ones on the shop's list of Burmese words
(design/burmese_words.txt, 11 Dec 2026) are shown in Burmese: see BURMESE at the end.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum

from pawnshop import about, calc
from pawnshop.calc import Interest, MonthsOwed, MonthsReason, RenewOption, RoundingDirection
from pawnshop.history import Event, EventKind
from pawnshop.lost import Hit
from pawnshop.repo import (
    APP_SIZE_FIT, APP_SIZES, CLOSING_TIME, COPY_LOG, OPENING_TIME, FETCH_LOG, PAYMENT_NOTE, PAPER_DAY, PAPER_MISMATCH, PAPER_PAYMENT, PAPER_RETRY, PHONE_LOG,
    SUMMARY_LOG, WORDS_BURMESE, WORDS_ENGLISH, CaseStatus, ClosingFigures, PhoneCopy, CaseStep, ItemType, Loan, LostCase,
    LostStep, Snapshot, Status, Told, Transaction, TxType,
)

# ------------------------------------------------------------ main window

APP_TITLE = about.APP_NAME
ABOUT = "About"
SAMPLE_BANNER = "SAMPLE DATA"
OPEN_BOSS_SCREEN = "Boss screen"
OPEN_CUSTOMER_SCREEN = "Customer screen"
CLOSE_CUSTOMER_SCREEN = "Close the customer screen"
TAB_COUNTER = "Counter"
TAB_NIGHT_ENTRY = "Night entry"
TAB_REPORTS = "Reports"
TAB_ADMIN = "Admin"
TAB_LOST = "Lost receipts"

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def today_header(day: date) -> str:
    """Wed 21 Oct 2026"""
    return f"{_WEEKDAYS[day.weekday()]} {calc.format_date(day)}"


KS = "Ks"
AMOUNT_KS = "{amount} Ks"

# ------------------------------------------------------------ write jobs

TYPE_NAMES = {
    TxType.PAWN: "Pawn",
    TxType.RENEW: "Renew",
    TxType.PARTIAL: "Partial payment",
    TxType.REDEEM: "Redeem",
    TxType.FORFEIT: "Forfeit",
    TxType.ADD_MONEY: "Add money",
}
STRIP_TITLE = "Receipts for the boss to write"
STRIP_SUBTITLE = "The same list shows on the boss's screen. Staff never write on the paper."
STRIP_EMPTY = "Nothing waiting. The tray is empty."
STRIP_BAR_EMPTY = "The tray is empty"  # the slim bar, in the header row
STRIP_MORE = "+{n} more →"
STRIP_SHOW = "Show"
STRIP_HIDE = "Hide"


def strip_bar(n: int) -> str:
    """The slim bar on short windows: 3 receipts for the boss"""
    return "1 receipt for the boss" if n == 1 else f"{n} receipts for the boss"



JOB_NUMBER = "No. {n}"
JOB_FROM_DAY = "from {date}"
NAME_AND_BOX = "{name} · {code}"
ITEM_TYPE = "Item type"
ITEM_TYPE_NAMES = {ItemType.NORMAL: "Normal", ItemType.SMALL_BOX: "Small box", ItemType.PACKAGE: "Package"}


def item_label(item: object) -> str:
    """W-1234 · Small box: anything with an item_code and an item_type (spec 3.11). On its own
    (a title, a table cell, a line of labels), so with the item type in Burmese (BURMESE)."""
    return f"{item.item_code} · {ITEM_TYPE_NAMES[item.item_type]}"


def item_label_en(item: object) -> str:
    """W-1234 · Small box, always in English: inside an English sentence, in Excel and on Boss OK."""
    return f"{item.item_code} · {ENGLISH.ITEM_TYPE_NAMES[item.item_type]}"


FIRST_LINE = "First line on the paper: {line}"
BOSS_WRITES = "Boss writes"
GIVEN_BACK = "Given back"
GIVEN_BACK_QUESTION = "Does the paper now end with {line}?"
GIVEN_BACK_QUESTION_ADD = "Does the paper now end with {line}, and did the customer get the {money} Ks?"
YES_GIVEN_BACK = "Yes, given back"
NO_BACK_TO_BOSS = "No, back to boss"
JOB_GIVE = "Give {money} Ks"  # an Add money's card on the Boss screen: the boss gives it with the line
JOB_GIVES = "· gives {money} Ks"  # ... and on the Counter's card, after "Boss writes"

# The boss cancels an Add money from its card (spec 3.14)
CANCEL_ADD_MONEY = "Cancel"
CANCEL_ADD_ASK = "The boss's password cancels this Add money."
CANCEL_ADD_YES = "Cancel it"
CANCEL_ADD_NO = "Keep it"
CANCEL_ADD_NEEDS_PASSWORD = "Type the password to cancel it."
CANCEL_ADD_REASON = "Cancelled by the boss before writing the new line"
CANCELLED_ADD = "Add money cancelled for {name} ({code}): the loan is back as it was. Nothing was given."
CANCELLED_ADD_INTEREST = "Give the {interest} Ks interest back to {name}."
CANCELLED_ADD_OK = "OK"

# ------------------------------------------------------------ find a loan

FIND_TITLE = "1 · Find the loan"
ORIGINAL_DATE = "Original date"
ORIGINAL_AMOUNT = "Original amount"
SEARCH = "Search"
PICK_TITLE = "2 · Pick the customer"
PICK_HINT = "Ask the customer's name and address first, then choose."
PICK_WAITING = "Matching loans show here after you search."
NO_MATCH = "No loan found for {date} and {amount}."
NO_MATCH_CHECK = "Check the date and amount on the first line of the receipt."
NO_MATCH_DAY = "No loan found for {date}."
NO_MATCH_DAY_CHECK = "Check the date on the first line of the receipt."
CARD_AMOUNT = "{amount} · {description}"  # a card when searching by the date alone
START_TITLE = "No customer chosen yet"
START_HINT = (
    "Search with the first line of the receipt, check the name and address, "
    "then pick the matching loan."
)


DATE_PLACEHOLDER = "10 Sep 2026"
ENTER_DATE = "Type the date like 10 Sep 2026, or pick it from the calendar."
CALENDAR_OPEN = "Pick the date from the calendar (Alt+↓)"
CALENDAR_TODAY = "Today"
CALENDAR_BACK = "Back"
CALENDAR_FORWARD = "Forward"
CALENDAR_YEARS = "{first} – {last}"
WEEKDAYS_SHORT = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
MONTHS_LONG = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
MONTHS_SHORT = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def matches(n: int, day: date, amount: int | None) -> str:
    """3 loans match 10 Sep 2026 · 455,000; by the date alone, 12 loans match 10 Sep 2026 · any amount"""
    found = "1 loan matches" if n == 1 else f"{n} loans match"
    if amount is None:
        return f"{found} {calc.format_date(day)} · any amount"
    return f"{found} {calc.paper_line(day, amount)}"


# ------------------------------------------------------------ status chips

CHIP_ACTIVE = "Active"
CHIP_WITH_BOSS = "Receipt with boss"
CHIP_DONE = "Done"
CHIP_FORFEITED = "Forfeited"
CHIP_REPORTED_LOST = "Receipt reported lost ({number})"
CHIP_DONE_NO_RECEIPT = "Done · no receipt"
CHIP_WAITING_COUNT = "Waiting to be counted: Count {n}"
CHIP_SPECIAL = "Special {rate}"
CHIP_PAST_YEAR = "Overdue"  # red, in Active's place: past its 1-year date (11 Dec 2026; Burmese on the shop's list)
# Boss OK's Look up (0.2.3): the status as one short coloured tag, and what the tag leaves out
TAG_COUNTING = "Counting"
TAG_REPORTED_LOST = "Receipt reported lost"
LOST_CASE_NOTE = "Lost-receipt case {number}"

# ------------------------------------------------------------ loan summary

FORFEITS = "Forfeits after {date}"  # the 1-year date; it can be forfeited from the day after
CLOSED = "Closed {date}"
TILE_ORIGINAL = "Original"
TILE_CURRENT = "Current amount"
TILE_RATE = "Rate"
TILE_COUNTING_FROM = "Counting from"
PAID_AHEAD_TILE = "Paid ahead"
RATE_BAND_LOW = "for {threshold} or less"
RATE_BAND_HIGH = "for over {threshold}"
RATE_BAND_SPECIAL = "Special rate"

# ------------------------------------------------------------ receipt check

RECEIPT_TITLE = "Check the receipt"
RECEIPT_HINT = "Each visit adds a line to the paper. The last line should read exactly like the green one."
RECEIPT_HINT_WAITING = (
    "The newest line is still with the boss. "
    "Until he writes it, the paper should end with the green line."
)
RECEIPT_HINT_CLOSED = "This loan is closed."
RECEIPT_SHOW_ALL = "Show all {n} lines"
RECEIPT_SHOW_FEWER = "Show only the last 2"
LINE_PAWNED = "Pawned"
LINE_RENEWED = "Renewed {months} · paid {total}"
LINE_PARTIAL = "Partial payment · paid {total}"
LINE_ADD_MONEY = "Add money · {money} more"
LAST_LINE = "Last line on the paper"
WAITING_LINE = "Waiting for the boss to write"
NOT_WRITTEN_LINE = "Not written"

# ------------------------------------------------------------ closed loan

LOAN_DONE = "Redeemed on {date} · paid {total} Ks"
LOAN_DONE_NO_PAYMENT = "Redeemed on {date}"
LOAN_FORFEITED = "Forfeited on {date}"
LOAN_FORFEITED_NO_DATE = "Forfeited"
NOTHING_TO_COLLECT = (
    "Nothing to collect. If the customer has this receipt in hand, "
    "check you picked the right name."
)

# ------------------------------------------------------------ collect

COLLECT_TITLE = "3 · Collect"
MODE_REDEEM = "Redeem"
MODE_RENEW = "Renew"
MODE_PARTIAL = "Partial payment"
MODE_ADD_MONEY = "Add money"
ROW_ADD_HOW_MUCH = "Add how much"
ROW_PAY_WHEN = "Interest"
PAY_NOW = "Pay interest now"
PAY_LATER = "Pay later"
ROW_NEW_LINE = "New line on the receipt"
PAYMENT_NOTE_FIELD = "Note (optional)"  # the Counter's note, saved with the payment (11 Dec 2026); Burmese on the list
PAYMENT_NOTE_PLACEHOLDER = "A short note, kept with the payment"
NOTE_LINE = "Note: {note}"  # wherever the payment shows: History, Reports, the receipts for the boss
ADD_HOW_MUCH_HINT = "Type how much more the customer takes."
PAY_WHEN_HINT = "Ask the customer: pay the interest owed now, or later."
ADD_LINE_TODAY = "Today's date: the interest is paid up to today."
ADD_LINE_KEPT = "The last line's date: all {amount} Ks counts from {date}."
ADD_NO_INTEREST = "Nothing now"
ADD_NO_INTEREST_DETAIL = "Paid later, on the whole amount from {date}."
ADD_PAID_AHEAD = "Paid until {date}. No money can be added before then."
ADD_LARGE = "The new amount, {amount} Ks, is more than {limit} Ks. Check it is right."
ADD_BOSS_NOTE = "The boss writes the new line and gives the customer the money, not you."
ADD_BOSS_NOTE_MORE = "After saving, the receipt goes in the boss's tray and shows in the list at the top."
ADD_GIVE = "The boss gives {name} {money} Ks"
ADD_NOTHING_NOW = "Nothing to collect now"
BUTTON_ADD_NOW = "Collect {total} Ks interest"
BUTTON_ADD_LATER = "Save: additional {money} Ks"  # "add" until 11 Dec 2026 (the shop's list)
NEXT_ADD_NOW = "Collect the interest. The receipt goes to the boss, who writes {line} and gives the {money} Ks."
NEXT_ADD_LATER = "Nothing is paid now. The receipt goes to the boss, who writes {line} and gives the {money} Ks."
NEXT_ADD_CHOOSE = "Choose how the interest is paid."
CONFIRM_ADD_NOW = "Collect {total} Ks interest from {name}?"
CONFIRM_ADD_LATER = "Add {money} Ks to {name}'s loan?"
CONFIRM_ADD_DETAIL = "The loan becomes {amount} Ks at {rate}. The boss gives {money} Ks when he writes {line}."
YES_ADD_LATER = "Yes, save it"
ROW_COUNTING_FROM = "Counting from"
ROW_TODAY = "Today"
ROW_TIME_PASSED = "Time passed"
ROW_MONTHS_OWED = "Months owed"
ROW_RENEW_FOR = "Renew for"
ROW_EXACT = "Interest (exact)"
ROW_INTEREST = "Interest to collect"
ROW_LOAN_AMOUNT = "Loan amount"
ROW_NEW_DATE = "New date on the receipt"
ROW_PAYING_OFF = "Paying off the loan"
ROW_NEW_AMOUNT = "New loan amount"
ROW_PARTIAL_DATE = "New date on the receipt"
ROUNDING_RULE = "Rounded to the nearest 500 Ks"
BOSS_WRITES_NOTE = "The boss writes on the receipt, not you."
BOSS_WRITES_NOTE_MORE = "After collecting, the receipt goes in the boss's tray and shows in the list at the top."
TOTAL_TITLE = "Total to collect"
NO_TOTAL = "–"

MONTHS_REASONS = {
    MonthsReason.FIRST_MONTH_FULL: "The first month is always charged in full.",
    MonthsReason.LEFTOVER_FREE: "Leftover 0–1 days are free.",
    MonthsReason.LEFTOVER_HALF: "Leftover 2–10 days count as half a month.",
    MonthsReason.LEFTOVER_FULL: "Leftover 11 or more days count as a full month.",
    MonthsReason.PAID_AHEAD: "Paid ahead: nothing is owed until {date}.",
}
NOT_STARTED = "Not started yet"

RENEW_PAYING_ALL = "Paying all {owed} owed."
RENEW_PAYING_SOME = "Paying {months} of the {owed} owed."
RENEW_WHOLE_MONTHS = "{months} from {start}, not today."
RENEW_WHOLE_MONTHS_TODAY = "{months} from {start}."
RENEW_SOME_MONTHS = "{months} from {start}. The rest is still owed, counted from this date."
RENEW_HALF_MONTH = "Includes a half month, so the new date is today."
PARTIAL_TODAY = "{date} (today)"
PARTIAL_PAID_AHEAD = "Stays {date}, because it is already paid until then."
NEW_AMOUNT = "{amount} Ks at {rate}"
RATE_CHANGES = "The new amount is {band}, so the rate goes {direction} from {old} to {new}."
RATE_BAND_LOW_TEXT = "{threshold} or less"
RATE_BAND_HIGH_TEXT = "over {threshold}"
RATE_UP = "up"
RATE_DOWN = "down"
RATE_CHANGES_SPECIAL = "The loan has the special rate, so the rate goes {direction} from {old} to {new}, the lower rate today."
PAYING_OFF_HINT = "Type how much of the loan they are paying off."
PAYING_OFF_INVALID = "That covers the whole loan. Use Redeem instead."

BUTTON_REDEEM = "Collect {total} Ks and release item"
BUTTON_RENEW = "Collect {total} Ks and renew"
BUTTON_PARTIAL = "Collect {total} Ks and update loan"
NEXT_REDEEM = "Take the receipt back. The loan is marked Done, then fetch the item."  # its number shows from the pick (11 Dec 2026)
NEXT_RENEW = "The receipt goes to the boss, who writes {line}."
NEXT_PARTIAL = "From today the loan is {amount} Ks at {rate}. The receipt goes to the boss, who writes {line}."
SEND_TO_COUNT = "Send to count"

CONFIRM_COLLECT = "Collect {total} Ks from {name}?"
CONFIRM_REDEEM = "The loan will be marked Done and the item released."
CONFIRM_RENEW = "The new date {date} is saved now. Then put the receipt in the boss's tray."
CONFIRM_PARTIAL = (
    "From today the loan becomes {amount} Ks at {rate}. Then put the receipt in the boss's tray."
)
GO_BACK = "Go back"
YES_COLLECTED = "Yes, money collected"

RECEIPT_WITH_BOSS_WARNING = "This receipt is still with the boss — get it back from the tray first"
RECEIPT_WITH_BOSS_BLOCKED = "Receipt No. {n} is still with the boss. Press Given back first."
ALREADY_PAID_UNTIL = "Already paid until {date}."

QUOTE_CHANGED = (
    "The amount to collect has changed (the date may have changed). "
    "Nothing was saved. Check the new total and confirm again."
)
SAVE_FAILED = "Nothing was saved: {reason}"

# ------------------------------------------------------------ after saving

# The Counter: a payment of today taken on the wrong loan, cancelled with the boss's OK (spec 3.15)
TODAY_PAYMENT_LINE = {
    TxType.REDEEM: "Redeemed today at {time} · {total} Ks",
    TxType.RENEW: "Renewed today at {time} · {total} Ks",
    TxType.PARTIAL: "Partial payment today at {time} · {total} Ks",
}


def today_payment_line(tx_type: TxType, time: str, total: str) -> str:
    """Redeemed today at 10:15 AM · 1,545,000 Ks"""
    return TODAY_PAYMENT_LINE[tx_type].format(time=time, total=total)


CANCEL_PAYMENT_BUTTON = {
    TxType.REDEEM: "Cancel this redeem…", TxType.RENEW: "Cancel this renewal…",
    TxType.PARTIAL: "Cancel this partial payment…",
}
CANCEL_PAYMENT_QUESTION = {
    TxType.REDEEM: "Cancel the redeem of {code}?", TxType.RENEW: "Cancel the renewal of {code}?",
    TxType.PARTIAL: "Cancel the partial payment on {code}?",
}
CANCEL_PAYMENT_DETAIL = (
    "Only if it was taken on the wrong loan. {code} goes back to exactly how it was before, and today's Total "
    "collected goes down by {total} Ks. The payment stays in Reports and History, crossed out, with the reason."
)
CANCEL_PAYMENT_REASON = "Why"
CANCEL_PAYMENT_REASON_HINT = "e.g. Wrong receipt: the customer wanted another loan"
CANCEL_PAYMENT_NEEDS_REASON = "Say why it is cancelled."
CANCEL_PAYMENT_YES = {
    TxType.REDEEM: "Cancel the redeem", TxType.RENEW: "Cancel the renewal", TxType.PARTIAL: "Cancel the partial payment",
}
CANT_CANCEL = "Today's payment can't be cancelled here: {why}."
CANCELLED_PAYMENT_DONE = {
    TxType.REDEEM: "The redeem of {code} is cancelled.", TxType.RENEW: "The renewal of {code} is cancelled.",
    TxType.PARTIAL: "The partial payment on {code} is cancelled.",
}
CANCELLED_GIVE_BACK = (
    "Give back {total} Ks, or use it for the customer's other loan. Give receipt {code} back to the customer."
)
CANCELLED_PUT_BACK_PHONE = "Item {code} goes back in its box: the boss presses Put back on his phone."
CANCELLED_PUT_BACK = "Item {code} goes back in its box."
CANCELLED_CROSS_OUT = "The boss crosses out the new line on receipt {code} ({line})."

SAVED_REDEEM = "Saved. Loan marked Done."
SAVED_RENEW = "Saved. Loan renewed for {months}."
SAVED_PARTIAL = "Saved. Partial payment recorded."
SAVED_ADD_MONEY = "Saved. Money added on the same item."
COLLECTED = "Collected {total} Ks from {name}."
COLLECTED_ADD_NOW = "Collected {total} Ks interest from {name}."
COLLECTED_ADD_LATER = "Nothing collected now: {name} pays the interest later."
ADD_RESULT_GIVE = "The boss gives {name} {money} Ks when he writes the new line."
FETCH_ITEM = "Fetch the item"
CHECK_ITEM = "Keep the receipt. Check the item matches: {description}."
TRAY = "Put the receipt in the boss's tray"
TRAY_NUMBER = "No. {n} in the list"
BOSS_WILL_WRITE = "The boss will write"
DONT_WRITE = (
    "Don't write on the receipt. When the boss gives it back, check the new line, "
    "then press <b>Given back</b> in the list at the top."
)
NEXT_CUSTOMER = "Next customer"
ITEM_CAPTION = "Item"

# ---------------------------------------------------------- money to count

COUNT_STRIP_TITLE = "Money to count"
COUNT_NUMBER = "Count {n}"
COUNTED = "Counted ✓"
COUNT_CANCEL = "Cancel"
COUNT_AMOUNT = "{total} Ks"
COUNT_SAVED_REDEEM = "Saved. Loan marked Done."
COUNT_SAVED_TRAY = "Saved. Put the receipt in the boss's tray: No. {n}"
COUNT_CANCELLED = "Cancelled. Nothing was saved."
COUNT_FAILED = "Count {n} was not saved: {reason}"
WAITING_COUNT_TITLE = "Waiting to be counted: Count {n}"
WAITING_COUNT_DO = "Press Counted ✓ or Cancel in Money to count first."
COUNTS_WAITING_TITLE = "Money still to count"

# --------------------------------------------------------- customer screen
# Everything customers read. Change these to show it in Burmese (spec 6.10).

CUSTOMER_WINDOW_TITLE = "Customer screen (F11: full screen)"
CUSTOMER_TITLE = "Please wait while we count your money"
CUSTOMER_AMOUNT = "{amount} Ks"
CUSTOMER_MORE = "+ {n} more"

# ------------------------------------------------------------ special rate

SPECIAL_RATE = "Special rate"
SPECIAL_ASK_ON = "Boss password to turn the special rate on"
SPECIAL_ASK_OFF = "Boss password to turn the special rate off"
SPECIAL_TURN_ON = "Turn on"
SPECIAL_TURN_OFF = "Turn off"
SPECIAL_NEEDS_PASSWORD = "Type the boss password."
SPECIAL_REASON_COUNTER = "Switched at the Counter with the password"
SPECIAL_REASON_NIGHT = "Set at Night entry"

# ------------------------------------------------------------ night entry

NIGHT_TITLE = "Night entry"
NIGHT_HINT = "Type in today's receipts. The app gives each item its number. Tab moves to the next box, Enter adds the loan."
ADD_LOAN_TITLE = "Add a loan"
FIELD_DATE = "Date on the receipt"
FIELD_CODE = "Next number"
FIELD_CODE_EDITING = "Item number"  # while a line is being edited, the box shows its own number
FIELD_NAME = "Name"
FIELD_ADDRESS = "Address"
FIELD_AMOUNT = "Amount"
FIELD_DESCRIPTION = "Item description and weight"
PLACEHOLDER_NAME = "Customer's name"
PLACEHOLDER_ADDRESS = "House no., street, township"
PLACEHOLDER_AMOUNT = "e.g. 500,000"
PLACEHOLDER_DESCRIPTION = "e.g. Gold chain · 8 pè"
RATE_FROM_AMOUNT = "Rate is set from the amount"
RATE_CHIP = "{rate} · {band}"
ADD_LOAN = "Add loan"
CLEAR_BOXES = "Clear boxes"
STILL_NEEDED = "Still needed: {fields}."
NEEDED = {
    "date": "date", "name": "name", "address": "address", "amount": "amount", "description": "description",
}
DATE_IN_FUTURE = "The date on the receipt can't be after today, {today}."
# The date is the app's (today, or yesterday before 6:00 AM); the boss changes it for late receipts.
LATE = "Late"
LATE_NOTE = "Late items: {date} (date changed by the boss)"
BACK_TO_TODAY = "Back to today"
LATE_ASK_TITLE = "Change the date for late receipts. The boss's password is needed each time."
LATE_ASK_APPROVED = "Change the date for late receipts. The boss approved it on his phone."
LATE_DATE_FIELD = "Date on the late receipts"
USE_DATE = "Use this date"
LATE_NEEDS_PASSWORD = "Type the password to change the date."
LATE_AFTER_TONIGHT = "Late receipts are from before tonight's date, {date}."
LATE_REASON = "Date changed by the boss at Night entry"
SET_YEAR_LETTER = "Set the letter for {year} in Admin"
WRITE_ON_ITEM = "Added. Write on the item:"
ADDED_DETAILS = "({name} · {description})"
EDIT_LINE_TITLE = "Edit {code}"
SAVE_LINE = "Save line"
CANCEL_EDIT = "Cancel"
FINISH_EDITING = "Finish editing {code} first: press Save line or Cancel."
TONIGHT_TITLE = "Tonight's entries"
TONIGHT_EMPTY = "Loans you add show here until you save them."
TONIGHT_HINT = "To fix a line, click it (or choose it and press F2). Only the last line can be removed."
NOTHING_TO_SAVE = "Nothing to save"
COLUMNS = ("#", "Date", "Item code", "Name", "Address", "Amount", "Rate", "Description")
REMOVE_ENTRY = "Remove {code} {name}"
SAVE_CODE_IN_USE = (
    "Nothing was saved: {code} is already used by another loan. "
    "Remove the lines from the end of the list back to it, and add them again."
)
SAVE_NUMBER_ORDER = (
    "Nothing was saved: {code} is not the next number, {expected} is. "
    "Remove the lines from the end of the list back to it, and add them again."
)
UNSAVED_TITLE = "Night entry is not saved"
AUTO_BACKUP_FAILED = "The loans are saved, but the automatic backup failed. Back up in Admin → Backup soon."
DRAFT_UNREADABLE = (
    "The unsaved list from last time couldn't be read, so it was not brought back. "
    "The file was kept in {path}. Please tell the boss."
)
DRAFT_NOT_KEPT = (
    "This list could not be kept on the computer ({reason}), so it would be lost "
    "if the app closed. Save it soon."
)


def loans_count(n: int) -> str:
    return "1 loan" if n == 1 else f"{n} loans"


def tonight_count(n: int, total: int) -> str:
    """3 waiting to save · 3,350,000 Ks lent"""
    return f"{n} waiting to save · {calc.format_ks(total)} Ks lent" if n else "Nothing waiting to save."


def save_label(n: int) -> str:
    return f"Save {loans_count(n)}" if n else NOTHING_TO_SAVE


def saved_text(n: int, total: int) -> str:
    return f"Saved {loans_count(n)} · {calc.format_ks(total)} Ks lent."


def unsaved_question(n: int) -> str:
    one = n == 1
    return (
        f"{loans_count(n)} in Night entry {'is' if one else 'are'} not saved yet, so the Counter "
        f"can't find {'it' if one else 'them'}. Close the app anyway? The list comes back next time."
    )


def counts_waiting_question(n: int) -> str:
    one = n == 1
    return (
        f"{'1 payment is' if one else f'{n} payments are'} still waiting in Money to count, and "
        f"{'it is' if one else 'they are'} not saved until someone presses Counted. "
        f"Close the app anyway? The list comes back next time."
    )


def restored_text(n: int, day: date, today: date) -> str:
    """Restored 5 unsaved entries from last night."""
    if day == today:
        when = "earlier today"
    elif day == today - timedelta(days=1):
        when = "last night"
    else:
        when = calc.format_date(day)
    return f"Restored {n} unsaved {'entry' if n == 1 else 'entries'} from {when}."


def restored_body(n: int) -> str:
    """Under it on Night entry: "it" for one entry, "them" only for more."""
    return "It is not saved yet. Check it, then press Save." if n == 1 else "They are not saved yet. Check them, then press Save."


def unlock_to_save(n: int) -> str:
    """Under it on the locked Night entry page."""
    return f"Unlock Night entry to check {'it' if n == 1 else 'them'} and save {'it' if n == 1 else 'them'}."


# ------------------------------------------------------------ reports

REPORTS_TITLE = "Reports"
CHANGE_DATE = "Change date"
EXPORT_EXCEL = "Export to Excel"
TILE_INTEREST = "Interest collected"
TILE_LOAN = "Loan money returned"
TILE_TOTAL = "Total collected"
TILE_TOTAL_DETAIL = "Interest + loan money"
COUNTER_REPORT = "Counter report"
ENTRY_REPORT = "Entry report"
FORFEITS_SECTION = "Forfeits"
TILE_NEW_LOAN_COUNT = "New loans"
TILE_NEW_LOAN_COUNT_DETAIL = "With this pawn date"
TILE_MONEY_LENT = "Money lent"
TILE_ITEM_TYPES = "Item types"
TILE_SPECIAL = "Special rate"
ENTRIES_TODAY = "Loans pawned today"
ENTRIES_ON = "Loans pawned on {date}"
ENTRY_COLUMNS = ("Item number", "Customer", "Amount", "Rate", "Description")
NO_ENTRIES = "No loans with this pawn date."
NO_ENTRIES_OF_TYPE = "No {type} loans with this pawn date."
PAYMENTS_TODAY = "Payments today"
FORFEITS_HIDDEN = "Hidden until the boss shows them: the eye asks for his OK."  # the forfeit lists (11 Dec 2026)
PAYMENTS_ON = "Payments on {date}"
FILTER_LABELS = {
    None: "All", TxType.REDEEM: "Redeem", TxType.RENEW: "Renew", TxType.PARTIAL: "Partial", TxType.ADD_MONEY: "Add money",
}
PAYMENT_COLUMNS = ("Type", "Customer", "Item code", "Interest", "Rounding", "Loan paid", "Given out", "Total")
TILE_GIVEN = "Money given out"
TILE_GIVEN_DETAIL = "Add money · {n}"
NET_CASH = "Net cash"
NET_CASH_TEXT = "Total collected {total} Ks − money given out {given} Ks"
NO_PAYMENTS = "No payments on this day."
NO_PAYMENTS_OF_TYPE = "No {type} payments on this day."
FORFEIT_SOON_TITLE = "Forfeit in the next 30 days"
FORFEIT_SOON_HINT = "These pass their 1-year date soon."
PAST_FORFEIT_TITLE = "Past the 1-year date"
PAST_FORFEIT_HINT = "These items now belong to the shop."
MARK_IN_ADMIN = "Mark them in Admin"
NO_FORFEIT_SOON = "Nothing can be forfeited in the next 30 days."
NO_PAST_FORFEIT = "Nothing is past its 1-year date."
FORFEIT_FROM_TODAY = "The two forfeit lists are counted from today, {today}, whatever day the report is for."
# Hidden until the boss shows them (spec 6.5): the title stays, dots for the numbers, and an eye.
HIDDEN_FIGURE = "••••••"
HIDDEN_COUNT = "••"
HIDDEN_DETAIL = "Hidden"
HIDDEN_CELL = "••••"  # a hidden figure in the payments table
SHOW_FIGURES = "Show the hidden figures (the boss's password)"
FIGURES_ASK = "Show the hidden figures: the boss types the password."
EXPORT_ASK = "Export to Excel: the file has every figure, so the boss types the password."
SHOW = "Show"
FIGURES_NEED_PASSWORD = "Type the password to show the figures."
EXPORT_NEEDS_PASSWORD = "Type the password to export."
FIGURES_SHOWN = "Every figure is showing. They hide again when you leave Reports, press Lock, or after 5 minutes."
EXPORT_TITLE = "Export to Excel"
EXPORT_FILE_TYPE = "Excel workbook (*.xlsx)"
EXPORTED = "Exported to Excel"
OPEN_FILE = "Open it"
EXPORT_FAILED = "The Excel file was not saved"
EXPORT_FAILED_BODY = "If the file is open in Excel, close it and try again. ({reason})"
_WEEKDAYS_LONG = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def long_date(day: date) -> str:
    """Wednesday, 21 October 2026"""
    return f"{_WEEKDAYS_LONG[day.weekday()]}, {day.day} {MONTHS_LONG[day.month - 1]} {day.year}"


def signed_ks(value: Decimal) -> str:
    """Rounding: +200, −150 (a minus sign, not a hyphen) or – for none."""
    if value > 0:
        return f"+{calc.format_ks(value)}"
    if value < 0:
        return f"−{calc.format_ks(-value)}"
    return "–"


def payments_count(n: int) -> str:
    return "1 payment" if n == 1 else f"{n} payments"


def filter_label(tx_type: TxType | None, n: int) -> str:
    """All (4), Redeem (2)"""
    return f"{FILTER_LABELS[tx_type]} ({n})"


def interest_detail(n: int, rounding: Decimal) -> str:
    """From 4 payments · rounding −130 Ks"""
    if not n:
        return "No payments on this day"
    return f"From {payments_count(n)} · rounding {signed_ks(rounding)} Ks"


def loan_detail(redeemed: int, partial: int) -> str:
    """2 redeemed, 1 partial payment"""
    parts = []
    if redeemed:
        parts.append(f"{redeemed} redeemed")
    if partial:
        parts.append("1 partial payment" if partial == 1 else f"{partial} partial payments")
    return ", ".join(parts) or "No loan money paid back"


def new_loans_detail(n: int) -> str:
    """Money lent: 3 new loans"""
    return f"{n} new {'loan' if n == 1 else 'loans'}" if n else "No new loans on this day"


def special_detail(n: int) -> str:
    """Of the new loans"""
    return "Of the new loans" if n else "No new loan has it"


def entry_rate(rate: Decimal, special: bool) -> str:
    """3% / Special 2.5%"""
    return CHIP_SPECIAL.format(rate=calc.format_rate(rate)) if special else calc.format_rate(rate)


def forfeit_soon_detail(amount: int, forfeit: date, forfeitable_from: date) -> str:
    """250,000 Ks · 1-year date 2 Nov 2026 · can be forfeited from 3 Nov 2026"""
    return (
        f"{calc.format_ks(amount)} Ks · 1-year date {calc.format_date(forfeit)}"
        f" · can be forfeited from {calc.format_date(forfeitable_from)}"
    )


def past_forfeit_detail(amount: int, forfeit: date) -> str:
    """120,000 Ks · 1-year date was 3 Oct 2026"""
    return f"{calc.format_ks(amount)} Ks · 1-year date was {calc.format_date(forfeit)}"


def days_until(days: int) -> str:
    """In 12 days"""
    return "Tomorrow" if days == 1 else f"In {days} days"


def days_past(days: int) -> str:
    """18 days past (the 1-year date; at least 1, as forfeiting starts the day after)"""
    return "1 day past" if days == 1 else f"{days} days past"


# ------------------------------------------------------------ Excel file

XL_COUNTER_SHEET = "Counter report"
XL_ENTRY_SHEET = "Entry report"
XL_FORFEITS_SHEET = "Forfeits"
XL_LOANS_SHEET = "All loans"
XL_TITLE = "{report} · {date}"
XL_SAMPLE = "SAMPLE DATA, not the shop's real loans"
XL_EXPORTED = "Exported {when}"
XL_SUMMARY = "Summary"
XL_NET_ROUNDING = "Net rounding"
XL_ENTRY_COLUMNS = ("Item number", "Customer", "Address", "Amount", "Rate", "Special rate", "Description")
XL_LOANS_TOTAL = "Total · {loans}"
XL_PAYMENTS = "Payments"
XL_PAYMENT_COLUMNS = (
    "Type", "Customer", "Item code", "Exact interest", "Interest", "Rounding", "Loan paid", "Given out", "Total",
    "Months paid", "Rate", "New amount", "New date on the receipt", "Note",
)
XL_TOTAL = "Total"
XL_FORFEIT_SOON_COLUMNS = (
    "Name", "Item code", "Current amount", "Counting from", "1-year date", "Can be forfeited from", "Days left",
)
XL_PAST_FORFEIT_COLUMNS = ("Name", "Item code", "Current amount", "Counting from", "1-year date", "Days past")
XL_NOTHING = "None"
XL_LOAN_COLUMNS = (
    "Item code", "Name", "Address", "Description", "Pawn date", "Original amount",
    "Current amount", "Rate", "Counting from", "1-year date", "Status", "Done date",
    "Receipt with boss", "Lost receipt case",
)
XL_STATUS = {Status.ACTIVE: CHIP_ACTIVE, Status.DONE: CHIP_DONE, Status.FORFEITED: CHIP_FORFEITED}
XL_YES = "Yes"


def export_file_name(day: date, sample: bool) -> str:
    """pawnshop_report_2026-10-21.xlsx"""
    return f"pawnshop_{'SAMPLE_' if sample else ''}report_{day.isoformat()}.xlsx"


# ------------------------------------------------------------ password (spec 6.1)

LOCK = "Lock"
LOCKED_TITLE = "{screen} is locked"
LOCKED_HINT = "Enter the password to open it."
PASSWORD = "Password"
UNLOCK = "Unlock"
TYPE_PASSWORD = "Type the password first."
WRONG_PASSWORD = "That is not the password. Try again."
SET_PASSWORD_TITLE = "Set the password"
SET_PASSWORD_HINT = (
    "Night entry, Admin and History share one password, and it shows Reports' hidden figures. "
    "The owner sets it now and can change it later in Admin."
)
NEW_PASSWORD = "New password"
REPEAT_PASSWORD = "Type it again"
SET_PASSWORD = "Set password"
PASSWORD_TOO_SHORT = "Use at least {n} letters or numbers."
PASSWORDS_DIFFER = "The two passwords are not the same. Type them again."
PASSWORD_SET_REASON = "Set when the app was first used"

# ------------------------------------------------------------ admin (spec 6.6)

ADMIN_TITLE = "Admin"
ADMIN_HINT = "Every change made here is saved in the change log, with the reason."
ADMIN_SECTIONS = {
    "edit": ("Edit a loan", "Fix any detail"),
    "forfeit": ("Forfeit items", "Past the 1-year date"),
    "rates": ("Rates", "For new loans"),
    "golive": ("Go-live date", "When the app started"),
    "numbers": ("Item numbers", "Yearly letters, next number"),
    "password": ("Password", "Change it"),
    "phones": ("Boss's phones", "Approve on the phone"),
    "backup": ("Backup", "Save or restore records"),
    "large": ("Large amounts", "Night entry asks"),
    "shop": ("Shop name", "Shown in About"),
    "screens": ("Screens", "Boss and customer"),
    "log": ("Change log", "Every admin change"),
}
SEARCH_LOANS = "Search by name, address or item code"
SEARCH_PLACEHOLDER = "e.g. Hnin, Bogyoke or W-12"
NO_LOAN_MATCHES = "No loan matches. Try part of a name, the street, or the item code."
MORE_MATCHES = "Showing the first {shown} of {total}. Type more to find the one you need."
PICK_A_LOAN = "Click the loan you want."
MATCH_DETAIL = "{address} · pawned {date} · {amount}"

EDIT_TITLE = "Edit a loan"
EDIT_FIELDS = {
    "item_code": "Item code",
    "item_type": "Item type",
    "customer_name": "Name",
    "address": "Address",
    "description": "Description and weight",
    "status": "Status",
    "pawn_date": "Original date (on the receipt)",
    "original_amount": "Original amount",
    "done_date": "Done date",
    "current_amount": "Current amount",
    "current_rate": "Rate",
    "current_start_date": "Counting from",
    "forfeit_from_date": "1-year date counts from",
}
FIRST_LINE_HINT = "The Counter finds the loan by these two. Change them only if they were typed wrong."
RATE_HINT = "The rate settings give {rate} for {amount}."
RATE_HINT_SPECIAL = "This loan has the special rate: {rate} for any amount."
FORFEIT_DATE_HINT = "1-year date: {date} · can be forfeited from {from_day}"
NO, YES = "No", "Yes"
DONE_DATE_EMPTY = "Only for Done loans"
REASON_LABEL = "Reason for this change (required)"
REASON_PLACEHOLDER = "e.g. Address typed short at night entry"
SAVE_CHANGES = "Save changes"
UNDO_EDITS = "Undo my edits"
NOTHING_CHANGED = "Nothing has changed yet."
TYPE_REASON = "Type the reason for this change."
EDIT_SAVED = "Saved. The change is in the change log."
EDIT_SAVED_MANY = "Saved {n} changes. They are in the change log."
EDIT_NOTES_TITLE = "Payments' notes"
EDIT_NOTES_HINT = "Staff can't change a payment's note once it is saved. Correct one here, with the reason: it goes in the change log."
EDIT_NO_PAYMENTS = "No payments yet."
CHANGE_NOTE = "Change note"
SAVE_NOTE = "Save note"


def payment_note_row(t: Transaction) -> str:
    """Admin's list: 21 Oct 2026 · Renew · 27,500 Ks · Note: comes back tomorrow"""
    note = NOTE_LINE.format(note=t.note) if t.note else NO_NOTE
    return f"{calc.format_date(t.business_date)} · {TYPE_NAMES[t.type]} · {calc.format_ks(t.total_paid or 0)} Ks · {note}"


NO_NOTE = "No note"
FIELD_NEEDED = "{field} can't be empty."
AMOUNT_NEEDED = "{field} must be more than 0."
RATE_NEEDED = "Type the rate as a number, e.g. 3 or 2.5."
DATE_NEEDED = "{field}: type the date like 10 Sep 2026."
DONE_NEEDS_DATE = "A Done loan needs its done date."
ACTIVE_HAS_NO_DONE_DATE = "An Active loan has no done date. Clear the done date, or change the status."
CODE_TAKEN = "{code} is already used by another loan."
CODE_NOT_GIVEN = "{code} hasn't been given yet. The next number is {next_code}."

FORFEIT_TITLE = "Forfeit items"
FORFEIT_HINT = "These loans are past their 1-year date. Once forfeited, the item belongs to the shop."
FORFEIT_DETAIL = "{amount} Ks · 1-year date was {date} ({ago})"
PAST_DATE = "Past date"
NOTHING_TO_FORFEIT = "Nothing is past its 1-year date."
TICK_ITEMS = "Tick the items to forfeit"
FORFEIT_REASON = "Past the 1-year date"
YES_FORFEIT = "Yes, mark them"

RATES_TITLE = "Rates"
RATES_HINT = "Monthly interest, set by the loan amount."
RATE_LOW_BAND = "{threshold} or less"
RATE_HIGH_BAND = "Over {threshold}"
THRESHOLD_LABEL = "Amount where the rate changes"
RATES_NOTE = "New rates apply to new loans only. Loans already saved keep the rate they were given."
ROUNDING_TITLE = "Rounding"
ROUNDING_TEXT = (
    "Interest is rounded to the nearest 500 Ks. Under 250 rounds down, 250 and up rounds up to 500. "
    "Under 750 rounds down to 500, 750 and up rounds up to the next 1,000."
)
SAVE_RATES = "Save rates"
RATES_SAVED = "Saved. New loans use these rates from now on."

# The go-live date (spec 10.6): loans from before it stay in the paper book.
GO_LIVE_TITLE = "Go-live date"
GO_LIVE_HINT = (
    "The first day the shop used the app. Loans from before it stay in the paper book until "
    "they finish: the Counter sends those receipts to the book, and Night entry won't take them."
)
GO_LIVE_NOW = "The app started on {date}."
GO_LIVE_NOT_SET = "Not set yet. Set it on the first day the shop uses the app."
GO_LIVE_FIELD = "First day in the app"
SAVE_GO_LIVE = "Save go-live date"
GO_LIVE_SAVED = "Saved. It is in the change log."
GO_LIVE_FUTURE = "The go-live date can't be after today, {today}."
GO_LIVE_AFTER_LOANS = "The app already has a loan from {date}, so the go-live date can't be later than that."
GO_LIVE_REASON = "Set in Admin"
BEFORE_GO_LIVE_COUNTER = "This receipt is from before the app started on {date}. Use the paper book."
BEFORE_GO_LIVE_ENTRY = "This receipt is from before the app started. Keep it in the paper book."
SAVE_BEFORE_GO_LIVE = (
    "{code} is from before the app started on {date}. Remove it from the list and keep it in the paper book."
)


def app_only_note(go_live: date | None) -> str:
    """Reports: the totals are the app's only, not the paper book's."""
    started = f", which started on {calc.format_date(go_live)}" if go_live else ""
    return f"Totals only include loans in the app{started}. Loans still in the paper book are not counted."
RATES_REASON = "Changed in Admin"

# Item numbers (spec 3.11): a yearly letter and a running number.
LETTERS_TITLE = "Yearly letters"
LETTERS_HINT = (
    "Each year's item numbers start with its letter: W-1, W-2, and so on, from 1 again every year. "
    "A letter belongs to one year, and can't change once a number has been saved with it."
)
LETTERS_COLUMNS = ("Year", "Letter", "Next number")
LETTER_YEAR = "Year"
LETTER_FIELD = "Letter"
SAVE_LETTER = "Save letter"
LETTER_SAVED = "Saved. It is in the change log."
LETTER_BAD = "Type one letter, A to Z."
LETTER_YEAR_BAD = "Type the year, e.g. 2027."
LETTER_TAKEN = "{letter} is already the letter for {year}. Each year needs its own."
LETTER_IN_USE = "{letter} has been used for {year}, so it can't change."
NEXT_TITLE = "Next number for {year}"
NEXT_HINT = (
    "At go-live, carry on from the paper book: if the book is at {letter}-3456, the next is 3457. "
    "It can't be a number already used."
)
NEXT_NO_LETTER = "Set the letter for {year} first."
NEXT_FIELD = "Next number"
NEXT_NOW = "The next item number is {code}."
NEXT_LAST = "The last one saved is {code}."
SAVE_NEXT = "Save next number"
NEXT_SAVED = "Saved. It is in the change log."
NEXT_BAD = "Type the number, e.g. 3457."
NEXT_USED = "{code} is already used. The next number must be {lowest} or higher."
LIST_HAS_NUMBERS = (
    "Tonight's list has unsaved {letter} numbers, which may already be on the items. "
    "Save the list in Night entry first."
)
NUMBERS_REASON = "Set in Admin"
RATE_NOT_NUMBER = "Type each rate as a number more than 0, e.g. 3 or 2.5."
THRESHOLD_NOT_AMOUNT = "Type the amount where the rate changes, e.g. 2,000,000."

PASSWORD_TITLE = "Password"
PASSWORD_HINT = "One password opens Night entry, Admin and History, and shows Reports' hidden figures."
CURRENT_PASSWORD = "Current password"
CHANGE_PASSWORD = "Change password"
CURRENT_PASSWORD_WRONG = "The current password is not right."
PASSWORD_CHANGED = "Password changed. Use the new one from now on."
PASSWORD_CHANGED_REASON = "Changed in Admin"
FORGOTTEN_PASSWORD = (
    "Forgotten password: on the shop PC, run scripts/reset_password.py from the "
    "project folder (see the README)."
)

# ------------------------------------------------------------ the boss's phones (spec 6.12)

PHONES_TITLE = "Boss's phones"
PHONES_HINT = (
    "The boss approves in the Boss OK app on his phone, so staff never see the password typed. "
    "Until a phone is added, the password is typed on the PC, as now."
)
PHONES_EMPTY = "No phone yet. The password is typed on the PC, as now."
PHONE_APP_CHECK = "Fingerprint or PIN"
REMOVE_PHONE = "Remove"
ADD_PHONE = "Add an approval phone"
ADD_BACKUP_PHONE = "Add the shop's backup phone"
ADD_PHONE_HINT = (
    "Approval phones (the boss's, and others that go out) approve, and keep no copy of the records. The shop's "
    "backup phone never leaves the shop: it keeps an encrypted copy for when the laptop is off, and approves "
    "nothing. The boss's OK, then scan the QR code in the Boss OK app on the new phone."
)
ADD_KIND_LINE = {
    "approval": "An approval phone: it approves, and keeps no copy of the records.",
    "backup": "The shop's backup phone: it keeps the copy of the records, and approves nothing.",
}
PHONE_KIND_CHIP = {"approval": "Approval phone", "backup": "Shop backup phone"}
MAKE_KIND = {"approval": "Make it the shop's backup phone", "backup": "Make it an approval phone"}
ACTION_PHONE_KIND = "Make {name} {kind}"
PHONE_KIND_CHANGED = {
    "approval": "{name} is an approval phone now. It deletes its copy of the records when it next connects.",
    "backup": "{name} is the shop's backup phone now. It takes a copy of the records when it next connects.",
}
ADD_PHONE_FIRST = "The boss password, once. After this phone, the boss approves on his phone."
# The restore code (Thant, 24 Nov 2026): the shop's backup phone's second key for Restore a PC from this phone
RESTORE_CODE_TITLE = {
    "add": "First, the restore code for the shop's backup phone",
    "kind": "First, the restore code for {name} as the shop's backup phone",
    "change": "A new restore code for {name}",
}
RESTORE_CODE_HINT = (
    "At least 8 digits. Restore a PC from this phone asks for it as well as the phone's PIN, so that someone "
    "who knows the PIN can't send the shop's records to another laptop. Write it down and keep it at home "
    "with the USB drive: the PC doesn't keep it."
)
RESTORE_CODE_FIELD = "Restore code (8 digits or more)"
RESTORE_CODE_AGAIN = "Type it again"
RESTORE_CODE_NEXT = "Next"
RESTORE_CODE_MISMATCH = "The two codes are not the same. Type them again."
CHANGE_RESTORE_CODE = "Change restore code"
ACTION_RESTORE_CODE = "New restore code for {name}"
RESTORE_CODE_SENT = "New restore code for {name}: the phone takes it when it next connects (within 10 minutes)."


def restore_code_text(at: str | None, waiting: bool) -> str:
    """Admin, on the shop's backup phone's line: its restore code (never the code itself)."""
    if waiting:
        return "Restore code: on its way to the phone…"
    if at:
        return f"Restore code: set {moment_text(datetime.fromisoformat(at))}"
    return "Restore code: not set. Restore a PC from this phone doesn't work until it is."

SHOW_ADD_QR = "Show the QR code"
ADD_PHONE_QR = "On the new phone, open Boss OK → Scan the QR code, and point the camera here."
ADD_PHONE_EXPIRES = "Works once, for 5 minutes."
HIDE_QR = "Hide the QR code"
ACTION_ADD_PHONE = "Add an approval phone"
ACTION_ADD_BACKUP_PHONE = "Add the shop's backup phone"
ACTION_REMOVE_PHONE = "Remove the phone {name}"
PHONE_ADDED_IN_APP = "Added: {name}, in the Boss OK app."
PHONE_REMOVED_RESULT = "Removed: {name}. It opens nothing any more."


def _since(moment: datetime, today: date) -> str:
    """2:14 PM, or 20 Nov 2026 · 2:14 PM on another day."""
    return clock_time(moment) if moment.date() == today else moment_text(moment)


def backup_state_text(connected: bool, up_to_date: bool, since: datetime, today: date) -> str:
    """The shop's backup phone in Admin: Connected · its copy is up to date / Away since 2:14 PM"""
    if connected:
        return "Connected · its copy is up to date" if up_to_date else "Connected · its copy is catching up"
    return f"Away since {_since(since, today)}"


def backup_phone_note(name: str, connected: bool, up_to_date: bool, since: datetime, today: date) -> str:
    """The closing summary: Shop backup phone: up to date / away since 2:14 PM"""
    who = f"Shop backup phone ({name})" if name else "Shop backup phone"
    if connected:
        return f"{who}: {'up to date' if up_to_date else 'catching up'}"
    return f"{who}: away since {_since(since, today)}"


def backup_away(name: str, since: datetime, today: date) -> str:
    """The PC's header, after 30 minutes away in shop hours: Backup phone away since 2:14 PM"""
    return f"Backup phone{f' ({name})' if name else ''} away since {_since(since, today)}"


def usb_note(at: str | None, now: datetime) -> tuple[str, bool]:
    """The closing summary: Last USB backup: yesterday 6:05 PM; a warning when more than a day old."""
    if not at:
        return "No USB backup yet: take one tonight", True
    moment = datetime.fromisoformat(at)
    if moment.date() == now.date():
        when = f"today {clock_time(moment)}"
    elif (now.date() - moment.date()).days == 1:
        when = f"yesterday {clock_time(moment)}"
    else:
        when = moment_text(moment)
    if now - moment > timedelta(days=1):
        return f"Last USB backup: {when}: more than a day ago. Take one tonight", True
    return f"Last USB backup: {when}", False


def phone_detail(added: str, last_used: str | None) -> str:
    """Added 17 Nov 2026 · last used 18 Nov 2026 · 9:15 AM"""
    used = f"last used {log_time(last_used)}" if last_used else "not used yet"
    return f"Added {calc.format_date(datetime.fromisoformat(added).date())} · {used}"


LAPTOP_TITLE = "This laptop on the Wi-Fi"
LAPTOP_HINT = (
    "Boss OK finds this laptop on the shop Wi-Fi by itself, even when its address changes: "
    "nothing to set on the router."
)
LAPTOP_ADDRESS_FIELD = "Its address now"
ADDRESS_NO_NETWORK = "This laptop is on no network now."
PHONE_PORT_FIELD = "Port"
PORT_NOT_NUMBER = "Type a port from 1024 to 65535, e.g. 8443."
SAVE_PORT = "Save"
PORT_SAVED = "Saved."
NEW_PORT_QUESTION = "Change the port to {port}?"
NEW_PORT_DETAIL = "Each phone saved the port when it was added: each one must be added again."
YES_SAVE = "Yes, save"
PAGE_RUNNING = "Boss OK reaches this laptop at {addresses}, port {port}."
PAGE_NOT_RUNNING = "The phone link starts with the first phone."
PAGE_FAILED = "The phone link could not start ({error}). The password still works on the PC."

# Boss OK's closing summary (spec 6.12, 0.2.4)
CLOSING_TITLE = "Closing summary"
CLOSING_HINT = (
    "At closing time the boss's phone buzzes with today's summary: Total collected (the Reports figure), "
    "the items given back and the receipts still with him. If the app is closed before then, it goes as it "
    "closes. In Boss OK the buzz must be on (More)."
)
CLOSING_TIME_FIELD = "Closing time"
OPENING_TIME_FIELD = "Opening time"
OPENING_TIME_HINT = ("Boss OK: between these times, a copy of the records older than 15 minutes shows amber while the "
                     "laptop isn't connected.")
OPENING_TIME_SAVED = "Saved. The shop opens at {opening} and closes at {closing}."
OPENING_AFTER_CLOSING = "The opening time must be before the closing time."
SAVE_CLOSING_TIME = "Save"
CLOSING_TIME_SAVED = "Saved. Today's summary goes at {time}."
CLOSING_TIME_NOT_READ = "Type a time with AM or PM, e.g. 6:00 PM (or 18:00)."
CLOSING_TIME_REASON = "Set in Admin"
CLOSING_NO_PHONE = "No phone is added yet: no summary is made."
CLOSING_NOT_YET = "Today: not made yet. It goes at {time}."
CLOSING_MADE = "Today: made at {time}. {phones}"
CLOSING_NO_PHONE_YET = "No phone has it yet: each gets it when it next connects today."
CLOSING_SENT_TO = "Sent to {phones}."
CLOSING_WHY_APP_CLOSED = "as the PC app closed"
# The phones' live copy (Boss OK 0.3.0)
COPY_REASONS = {
    "first": "its first copy",
    "generation": "the records were upgraded or restored",
    "behind": "it was too far behind",
    "check": "its check found a difference",
    "asked": "asked for on the phone",
}
COPY_NONE = "Copy: none yet"


def copy_newer_text(phone: str, newer) -> str:
    """Boss's Samsung had newer records than this PC (change 18,500; this PC 18,200). Its copy was kept on the phone."""
    if newer.comparable:
        than = f"change {newer.phone_change:,}; this PC {newer.pc_change:,}"
    else:
        mine = log_time(newer.pc_newest) if newer.pc_newest else "none"
        than = f"its newest from {log_time(newer.phone_newest)}; this PC's from {mine}"
    return f"{phone} had newer records than this PC ({than}). Its copy was kept on the phone."


COPY_DELETED_REASONS = {"90 days": "90 days without reaching the laptop"}


def copy_log_text(event: str | None, details: str | None) -> str:
    """The change log: A fresh full copy to Boss's Samsung at change 18,432 (its first copy)"""
    try:
        d = json.loads(details or "{}")
    except ValueError:
        d = {}
    phone, change = d.get("phone", ""), int(d.get("change") or 0)
    if event == "full":
        why = COPY_REASONS.get(d.get("reason", ""), d.get("reason", ""))
        return f"A fresh full copy to {phone} at change {change:,}" + (f" ({why})" if why else "")
    if event == "differed":
        return f"{phone}'s copy differed from the PC's at change {change:,}: it takes a fresh full copy"
    if event == "newer":
        from pawnshop.live_copy import Newer

        return copy_newer_text(phone, Newer(int(d.get("phone_change") or 0), int(d.get("pc_change") or 0),
                                            d.get("phone_newest", ""), d.get("pc_newest", ""), bool(d.get("comparable"))))
    if event == "deleted":
        on = d.get("on", "")
        when = change_value("pawn_date", on) if on else "–"
        why = COPY_DELETED_REASONS.get(d.get("reason", ""), d.get("reason", ""))
        return f"{phone} deleted its copy on {when}" + (f" ({why})" if why else "")
    return f"{event}: {details}"


def copy_detail(copy: PhoneCopy | None, latest: int, newer: dict | None = None) -> str:
    """Admin → Boss's phones, under each phone: Copy: change 18,432 of 18,432 · caught up 20 Nov 2026 · 2:14 PM
    (and, if it came with newer records than this PC since its last restore, that note)."""
    if copy is None:
        return COPY_NONE + ("\n" + copy_log_text("newer", json.dumps(newer)) if newer else "")
    text = f"Copy: change {copy.change:,} of {latest:,}"
    if copy.caught_up_at:
        text += f" · {'caught up' if copy.change == latest else 'last caught up'} {log_time(copy.caught_up_at)}"
    else:
        text += " · not caught up yet"
    if copy.checked_at:
        text += f" · check {'agreed' if copy.check_ok else 'differed'} {log_time(copy.checked_at)}"
    if newer:
        text += "\n" + copy_log_text("newer", json.dumps(newer))
    return text


# Boss OK's Today page
TODAY_SUMMARY_GOES = "The closing summary goes at {time}."
TODAY_SUMMARY_SENT = "Closing summary sent at {time}."
TODAY_SUMMARY_SENT_EARLY = "Closing summary sent at {time}, as the PC app closed."
TODAY_CHANGED = "Changed after the summary at {time}"
TODAY_SUMMARY_SAID = "The summary said: {line}"


def items_out_text(count: int) -> str:
    """12 items out"""
    return "no items out" if count == 0 else "1 item out" if count == 1 else f"{count} items out"


def receipts_with_you_text(count: int) -> str:
    """2 receipts still with you"""
    if count == 0:
        return "no receipts with you"
    return "1 receipt still with you" if count == 1 else f"{count} receipts still with you"


def collected_text(collected: int) -> str:
    """collected 4,250,000 Ks (or: nothing collected yet)"""
    return f"collected {calc.format_ks(collected)} Ks" if collected else "nothing collected yet"


def closing_line(figures: ClosingFigures) -> str:
    """Today: collected 4,250,000 Ks · 12 items out · 2 receipts still with you"""
    parts = [collected_text(figures.collected)]
    if figures.collected or figures.items_out:
        parts.append(items_out_text(figures.items_out))
    parts.append(receipts_with_you_text(figures.with_boss))
    return "Today: " + " · ".join(parts)


def closing_warning(figures: ClosingFigures) -> str:
    """Only if there are any: 3 items to fetch not marked Done · 1 count still open"""
    parts = []
    if figures.not_done:
        parts.append("1 item to fetch not marked Done" if figures.not_done == 1
                     else f"{figures.not_done} items to fetch not marked Done")
    if figures.open_counts:
        parts.append("1 count still open" if figures.open_counts == 1 else f"{figures.open_counts} counts still open")
    return " · ".join(parts)


def summary_said(figures: ClosingFigures) -> str:
    """The Today page, when it changed after: The summary said: collected 4,250,000 Ks · 12 items out"""
    parts = [collected_text(figures.collected)]
    if figures.collected or figures.items_out:
        parts.append(items_out_text(figures.items_out))
    return TODAY_SUMMARY_SAID.format(line=" · ".join(parts))


def closing_log_text(event: str | None, details: str | None) -> str:
    """The change log: Sent to Boss's Samsung: Today: collected 4,250,000 Ks · 12 items out · …"""
    try:
        d = json.loads(details or "{}")
        figures = ClosingFigures(*(int(d.get(name, 0)) for name in (
            "collected", "items_out", "with_boss", "not_done", "open_counts")))
    except (ValueError, TypeError):
        return f"{event}: {details}"
    text = f"Sent to {d.get('phone', '')}: {closing_line(figures)}"
    warning = closing_warning(figures)
    if warning:
        text += f" · {warning}"
    if d.get("made_at"):
        made = clock_time(datetime.fromisoformat(d["made_at"]))
        text += f" (made at {made}{', ' + CLOSING_WHY_APP_CLOSED if d.get('why') == 'app_closing' else ''})"
    return text

USE_YOUR_PHONE = "Use your phone"
BOSS_CHECK_HINT = "Open Boss OK on the boss's phone and approve."
STOP_ASKING = "Stop asking"
BOSS_CHECK_REFUSED = "Refused on {phone}."
BOSS_CHECK_EXPIRED = "No answer in 60 seconds."
BOSS_CHECK_CANCELLED = "Asked somewhere else instead."
ASK_AGAIN = "Ask again"
PASSWORD_INSTEAD = "Type the password here instead"
PASSWORD_INSTEAD_OK = "OK"
BOSS_CHECK_PAGE_DOWN = "The phone link is not running ({error}). Type the password here instead."
# A receipt card's one line (spec 6.12), beside Ask again and Stop asking: short. The
# change log has it in full (and names the phone).
BOSS_CHECK_REFUSED_SHORT = "Refused on phone."
BOSS_CHECK_EXPIRED_SHORT = "No answer in 60 s."
BOSS_CHECK_CANCELLED_SHORT = "Asked elsewhere."
BOSS_CHECK_PAGE_DOWN_SHORT = "Phone link not running."
BOSS_CHECK_WRONG_SHORT = "Wrong password."
BOSS_CHECK_WAIT_SHORT = "5 wrong: wait {seconds} s."


# What the boss's phone shows is asking (and the change log says it was for).
ACTION_OPEN = "Open {screen}"
ACTION_NIGHT_DATE = "Change Night entry's date"
ACTION_SHOW_FIGURES = "Show Reports' hidden figures"
ACTION_EXPORT_REPORTS = "Export Reports to Excel"
ACTION_SPECIAL_ON = "Turn on the special rate · {loan}"
ACTION_SPECIAL_OFF = "Turn off the special rate · {loan}"
ACTION_PAST_YEAR = "Allow a payment past the 1-year date · {loan}"
ACTION_CANCEL_ADD = "Cancel the Add money · {loan} · {money} Ks"
ACTION_REDEEM_LOST = "Redeem {case} without the receipt · {total} Ks"
ACTION_NOT_FOUND = "Close {case} as not found"
ACTION_CANCEL_PAYMENT = {  # the phone's lock screen shows only the words before the first " · "
    TxType.REDEEM: "Cancel a redeem · {loan} · {total} Ks · {reason}",
    TxType.RENEW: "Cancel a renewal · {loan} · {total} Ks · {reason}",
    TxType.PARTIAL: "Cancel a partial payment · {loan} · {total} Ks · {reason}",
}
ACTION_CANCEL_LOST = "Cancel the lost receipt {case} · {loan} · {reason}"
ACTION_CHANGE_PASSWORD = "Change the password"
LOCKED_PHONE_HINT = "The boss approves on his phone."
PASSWORD_ON_PHONE = (
    "Change it on the boss's phone: open Boss OK, then Change the boss password. "
    "Nobody at the PC sees it typed."
)
PASSWORD_CHANGED_ON_PC_REASON = "Changed in Admin, typed on the PC"


def countdown(seconds: int) -> str:
    """0:54"""
    return f"{seconds // 60}:{seconds % 60:02d}"


def password_changed_on_phone(phone: str) -> str:
    return f"Changed on the boss's phone ({phone})"


# The two kinds of phone (24 Nov 2026)
PHONE_KIND_NAMES = {"approval": "an approval phone", "backup": "the shop's backup phone"}

PHONE_LOG_WHAT = {
    "approved": "Boss's OK", "refused": "Boss's OK", "expired": "Boss's OK", "cancelled": "Boss's OK",
    "check_failed": "Boss's OK", "wrong_password": "Wrong password", "waiting": "Wrong password",
    "added": "Boss's phones", "removed": "Boss's phones", "add_failed": "Boss's phones", "port": "Phone link",
    "kind": "Boss's phones",
    "restore_code_new": "Restore code", "restore_code_set": "Restore code", "restore_code_lost": "Restore code",
    "restore_code_wrong": "Restore code",
    # From before B5 (18 Nov 2026): the phone web page's settings. The rows stay, and read as before.
    "name": "Phone page", "address": "Phone page", "options": "Phone page",
}


def _where(where: str) -> str:
    return "the PC" if where == "PC" else where.replace("phone ", "the phone ", 1) if where else "–"


def phone_log_text(event: str | None, details: str | None) -> str:
    """A row of the boss's phones in the change log, as people read it. Rows from before
    B5 (the web page: passkeys, its name, address and options) read as they always did."""
    try:
        d = json.loads(details or "{}")
    except ValueError:
        d = {}
    action, phone = d.get("action", ""), d.get("phone", "")
    if event == "approved":
        how = d.get("how", "")
        if how == "password on the PC":
            return f"{action}: the password typed on the PC"
        if how == "the app":
            return f"{action}: approved in the Boss OK app on {phone} (fingerprint or the phone's PIN)"
        way = "with the password" if how == "password on the phone" else "(fingerprint, face or screen lock)"
        return f"{action}: approved on {phone} {way}"
    if event == "check_failed" and d.get("way") == "app":
        return f"{action}: the fingerprint check failed in the Boss OK app on {phone}"
    if event == "added" and d.get("kind") == "backup":
        return f"Added {phone} (Boss OK app) as the shop's backup phone"
    if event == "added" and d.get("way") in ("app", "restore"):
        return f"Added {phone} (Boss OK app)" + (" as an approval phone" if d.get("kind") == "approval" else "")
    if event == "kind":
        return f"{phone}: now {PHONE_KIND_NAMES.get(d.get('new', ''), d.get('new', ''))}" + (
            " (its copy of the records is deleted)" if d.get("new") == "approval" else "")
    if event == "restore_code_wrong":  # 24 Nov 2026: typed on the backup phone, told when it next connects
        try:
            when = moment_text(datetime.fromisoformat(d.get("at", "")))
        except ValueError:
            when = d.get("at", "") or "–"
        to = f", to restore the PC at {d['pc']}" if d.get("pc") else ""
        if d.get("locked"):
            return f"{phone}: wrong restore code on {when}{to}: 5 wrong, Restore locked for an hour"
        return f"{phone}: wrong restore code on {when}{to} ({d.get('left', 0)} more tries before it locks)"
    texts = {
        "refused": f"{action}: refused on {phone}",
        "expired": f"{action}: no answer in 60 seconds",
        "cancelled": f"{action}: cancelled",
        "check_failed": f"{action}: the passkey check failed on {phone}",
        "wrong_password": f"Wrong password on {_where(d.get('where', ''))}" + (f" ({d['action']})" if action else ""),
        "waiting": f"5 wrong passwords: wait {d.get('seconds', 60)} s ({_where(d.get('where', ''))})",
        "added": f"Added {phone} ({'fingerprint or face' if d.get('passkey') else 'password only'})",
        "add_failed": f"A phone was not added: {d.get('reason', '')}",
        "removed": f"Removed {phone}" + (" (it used the web page, which is gone: add it again in Boss OK)"
                                         if d.get("way") == "web page" else ""),
        "port": f"Port {d.get('old') or '–'} → {d.get('new') or '–'}",
        "restore_code_new": f"New restore code for {phone} (on its way to the phone; the PC doesn't keep it)",
        "restore_code_set": f"{phone} took its new restore code",
        "restore_code_lost": f"{phone} didn't take its new restore code within 10 minutes: set it again",
        "name": f"Name {d.get('old') or '–'} → {d.get('new') or '–'}" + (" (new shop certificate)" if d.get("new_certificate") else ""),
        "address": f"Laptop's address {d.get('old') or '–'} → {d.get('new') or '–'}",
        "options": (
            f"Port {d.get('port')} · QR codes open the {'address' if d.get('use_address') else 'name'}"
            f" · discoverable passkey {ON if d.get('discoverable') else OFF}"
        ),
    }
    return texts.get(event, f"{event}: {details}")

def fetch_log_text(event: str | None, details: str | None) -> str:
    """Boss OK's Items to fetch in the change log: W-21 · Normal: done on Boss's Samsung"""
    try:
        d = json.loads(details or "{}")
    except ValueError:
        d = {}
    try:
        kind = ENGLISH.ITEM_TYPE_NAMES[ItemType(d.get("type", "normal"))]  # the change log stays English
    except ValueError:
        kind = d.get("type", "")
    item = f"{d.get('code', '')} · {kind}"
    if event == "done":
        return f"{item}: done on {d.get('phone', '')}"
    if event == "put_back":  # its count was cancelled (Boss OK 0.2.3)
        return f"{item}: put back on {d.get('phone', '')} (its count was cancelled)"
    return f"{item}: not done after all (undone on {d.get('phone', '')})"


BACKUP_TITLE = "Backup"
BACKUP_HINT = "All the shop's records are in one file. Back up to a USB drive regularly."
LAST_BACKUP = "Last backup (Back up now)"
LAST_AUTO_BACKUP = "Last automatic backup"
BACKUP_FOLDER = "Backup folder"
NEVER = "Never"
NO_FOLDER = "Not chosen yet"
AUTO_BACKUP_DETAIL = "After every Night entry save and when the app closes. The newest {n} are kept in {folder}"
DATABASE_FILE = "Database file: {path}"
BACK_UP_NOW = "Back up now"
CHANGE_FOLDER = "Change folder"
CHOOSE_BACKUP_FOLDER = "Choose the backup folder (e.g. the USB drive)"
FOLDER_REASON = "Changed in Admin"
BACKED_UP = "Backup saved: {path}"
BACKUP_FOLDER_MISSING = "The backup folder {folder} can't be found. Plug in the USB drive, or press Change folder."
BACKUP_FAILED = "The backup was not saved: {reason}"
USB_OLD = "More than a day ago: back up to the USB drive tonight. It is the copy for a fire or a burglary."
USB_NEVER = "No USB backup yet: back up to the USB drive tonight. It is the copy for a fire or a burglary."
RESTORE_TITLE = "Restore from a backup"
RESTORE_HINT = "Replaces all current records with the backup file. A copy of the current records is made first."
CHOOSE_BACKUP_FILE = "Choose backup file…"
BACKUP_FILE_TYPE = "Pawn shop backup (*.db)"
RESTORE_QUESTION = "Replace all records with {file}?"
RESTORE_DETAIL = "It has {loans}, last changed {when}. The current records are copied to the backups folder first."
YES_RESTORE = "Yes, restore"
RESTORED = "Restored from {file}. The records from before are kept in {copy}"
RESTORE_REASON = "Restored in Admin"
RESTORE_FAILED = "Nothing was restored: {reason}"
# A PC restored from the boss's phone (Boss OK 0.3.0, Admin → Backup)
RESTORE_FROM_PHONE = "Restore from the boss's phone…"
RESTORE_PHONE_TITLE = "A new or repaired PC"
RESTORE_PHONE_HINT = ("The records from the copy on the boss's phone, as of the last time it was connected to this"
                      " shop's laptop. A copy of the current records is made first.")
RESTORE_PHONE_SCAN = "On the boss's phone: More → Restore a PC from this phone, then scan this code."
RESTORE_PHONE_WAITING = "Waiting for the phone…"
RESTORE_PHONE_EXPIRES = "The code works once, for 10 minutes. Nothing is replaced until you choose Yes, restore here."
RESTORE_PHONE_CHECKING = "Checking the copy from {phone}…"
RESTORE_PHONE_QUESTION = "Replace all records with {phone}'s copy?"
RESTORE_PHONE_DETAIL = ("{loans} · last change {when} · from {phone} ({which}). Anything done on the old PC after"
                        " that is not in it. The current records are copied to the backups folder first.")
RESTORE_PHONE_FAILED = "The copy from {phone} didn't pass the checks, so nothing was changed: {problem}."
RESTORE_PHONE_RAN_OUT = "The code ran out before a phone sent its copy. Nothing was changed."
RESTORE_PHONE_CANCELLED = "Cancelled on the phone. Nothing was changed."
RESTORE_PHONE_NO_LINK = "The phone link can't start, so the phone can't reach this PC: {error}"
RESTORED_FROM_PHONE = ("Restored from {label}. The records from before are kept in {copy}. {phone} is added to this"
                       " PC; add the other phones again in Admin → Boss's phones. Next: enter any payments taken on"
                       " paper, then Back up now.")
RESTORE_PHONE_REASON = "Restored from the boss's phone in Admin"
# Restoring older records onto a PC that has newer ones (24 Nov 2026): said in red before Yes, restore
RESTORE_OLDER_COPY = "This PC has records up to {pc}. Restoring this copy removes everything after {copy}."
RESTORE_OLDER_FILE = "This PC has records up to {pc}. Restoring this file removes everything after {copy}."
# Before a backup file is restored: a phone with newer records (the newer-records rule)
RESTORE_FROM_THE_PHONE = "Restore from the phone"
RESTORE_FILE_ANYWAY = "Restore the file anyway"
NEWER_ON_PHONE_DETAIL = ("The backup file's newest records are from {when}. What was done after that would not be on"
                         " this PC.")
BAD_BACKUP = {
    "not_database": "This file is not a pawn shop backup.",
    "damaged": "This backup file is damaged, so it can't be used.",
    "too_new": "This backup was made by a newer version of the app.",
    "not_pawnshop": "This file is not a pawn shop backup.",
    "sample": "This is a backup of the sample database, not the shop's records.",
}

LOG_TITLE = "Change log"
LOG_HINT = "Every change made in Admin, newest first. Entries cannot be edited or deleted."
LOG_COLUMNS = ("When", "Loan", "What changed", "Before → after", "Reason")
LOG_EMPTY = "No changes yet."
LOG_SHOWING = "Showing the newest {shown} of {total} changes."
LOG_BOSS_OKS = "Boss's OKs only"
LOG_BOSS_OKS_HINT = "How each of the boss's OKs ended: approved, refused, no answer, cancelled."
LOG_NO_BOSS_OKS = "No boss's OKs yet."
SHOW_MORE = "Show more"
LOG_ALL_NEW_LOANS = "All new loans"
LOG_SETTINGS = "–"
LOG_HIDDEN = "(not shown)"
LOG_WHAT = {
    **EDIT_FIELDS,
    "rate_low": "Rate, low band",
    "rate_high": "Rate, high band",
    "rate_threshold": "Rate threshold",
    "backup_folder": "Backup folder",
    "partial_resets_forfeit": "Partial payment restarts 1-year date",
    "password": "Password",
    "restore": "Restored from backup",
    "restore_phone": "Restored from the boss's phone",
    "go_live_date": "Go-live date",
    "shop_name": "Shop name",
    "year_letter": "Yearly letter",
    "next_item_number": "Next item number",
    "large_amount": "Large amount check",
    "special_rate": "Special rate",
    "late_entry": "Late item",
    "past_forfeit_payment": "Payment past the 1-year date",
    "add_money_cancelled": "Add money cancelled",
    "payment_cancelled": "Payment cancelled (wrong loan)",
    PAYMENT_NOTE: "Payment note",
    PAPER_DAY: "Payments taken on paper",
    PAPER_PAYMENT: "Entered later from paper",
    PAPER_MISMATCH: "Paper payment didn't match",
    PAPER_RETRY: "Paper payment: another try",
    FETCH_LOG: "Item to fetch",
    SUMMARY_LOG: "Closing summary",
    COPY_LOG: "Phone's copy",
    CLOSING_TIME: "Closing time",
    OPENING_TIME: "Opening time",
    # Admin's old Lost receipt marks (the change log keeps them; now the Lost receipts tab).
    "lost_receipt": "Receipt lost",
    "lost_receipt_note": "Lost receipt note",
}


def loan_label(code: str, name: str) -> str:
    """C-07 · Daw Hnin Wai"""
    return f"{code} · {name}"


def forfeit_button(n: int) -> str:
    return f"Mark {n} {'item' if n == 1 else 'items'} as forfeited" if n else TICK_ITEMS


def forfeit_question(n: int) -> str:
    return f"Mark {n} {'item' if n == 1 else 'items'} as forfeited?"


def forfeit_done(n: int) -> str:
    return f"Marked {n} {'item' if n == 1 else 'items'} as forfeited. They are in the change log."


def when_text(stamp: str, today: date) -> str:
    """2:14 PM today · 2:14 PM yesterday · 19 Nov 2026 · 2:14 PM"""
    moment = datetime.fromisoformat(stamp)
    if moment.date() == today:
        return f"{clock_time(moment)} today"
    if (today - moment.date()).days == 1:
        return f"{clock_time(moment)} yesterday"
    return moment_text(moment)


def copy_kind_text(kind: str, made: str) -> str:
    """Which of a phone's copies (Boss OK sends which): its newest copy, 20 Nov 2026 · 2:14 PM"""
    when = log_time(made) if made else "–"
    if kind == "nightly":
        return f"its nightly copy of {calc.format_date(datetime.fromisoformat(made).date())}" if made else "its nightly copy"
    if kind == "before-refresh":
        return f"its copy before the refresh on {when}"
    return f"its newest copy, {when}"


def restore_phone_label(phone: str, kind: str, made: str) -> str:
    """The change log's name for it: Boss's Samsung's newest copy, 20 Nov 2026 · 2:14 PM"""
    return f"{phone}'s {copy_kind_text(kind, made).removeprefix('its ')}"


def newer_on_phones_text(phones: list[tuple[str, str]], today: date) -> str:
    """Boss's Samsung has newer records (2:14 PM today). Restore from the phone instead?"""
    named = [f"{phone} ({when_text(at, today)})" if len(phones) > 1 else phone for phone, at in phones]
    who = named[0] if len(named) == 1 else ", ".join(named[:-1]) + " and " + named[-1]
    if len(phones) == 1:
        return f"{who} has newer records ({when_text(phones[0][1], today)}). Restore from the phone instead?"
    return f"{who} have newer records. Restore from a phone instead?"


def log_time(stamp: str) -> str:
    """'2026-10-21 21:15:00' -> 21 Oct 2026 · 9:15 PM"""
    return moment_text(datetime.fromisoformat(stamp))


def clock_time(moment: datetime) -> str:
    """9:15 PM"""
    return f"{moment.hour % 12 or 12}:{moment:%M} {'AM' if moment.hour < 12 else 'PM'}"


def moment_text(moment: datetime) -> str:
    """21 Oct 2026 · 9:15 PM"""
    return f"{calc.format_date(moment.date())} · {clock_time(moment)}"


# How the change log shows a field's value (Admin's Change log and History).
DATE_FIELDS = {"pawn_date", "current_start_date", "forfeit_from_date", "done_date", "go_live_date"}
AMOUNT_FIELDS = {"original_amount", "current_amount", "rate_threshold", "large_amount"}
RATE_FIELDS = {"current_rate", "rate_low", "rate_high"}


ON, OFF = "On", "Off"


def change_value(what: str, value: str | None) -> str:
    """A change-log value as people read it: 10 Sep 2026, 455,000, 3%, Active, Yes."""
    if what == "password":
        return LOG_HIDDEN
    if value is None or value == "":
        return "–"
    if what in DATE_FIELDS:
        return calc.format_date(date.fromisoformat(value))
    if what in AMOUNT_FIELDS:
        return calc.format_ks(int(value))
    if what in RATE_FIELDS:
        return calc.format_rate(Decimal(value))
    if what == "status":
        return XL_STATUS[Status(value)]
    if what == "item_type":
        return ENGLISH.ITEM_TYPE_NAMES[ItemType(value)]  # the change log stays English
    if what == "lost_receipt":
        return YES if value == "1" else NO
    if what == "special_rate":
        return ON if value == "1" else OFF
    if what in (CLOSING_TIME, OPENING_TIME):
        try:
            return clock_time(datetime.combine(date.min, time.fromisoformat(value)))
        except ValueError:
            return value
    return value


def late_entry_text(entered: str | None, receipt_date: str | None) -> str:
    """A late receipt in the change log: Receipt date 10 Nov 2026, entered on 14 Nov 2026"""
    return LATE_LOG.format(date=change_value("pawn_date", receipt_date), entered=change_value("pawn_date", entered))


LATE_LOG = "Receipt date {date}, entered on {entered}"


def add_cancel_text(money: str | None, interest: str | None) -> str:
    """500,000 Ks · interest 30,000 Ks given back (the change log's values are whole kyat)."""
    text = f"{calc.format_ks(int(money or 0))} Ks"
    return text + (f" · interest {calc.format_ks(int(interest))} Ks given back" if interest else "")


def past_year_text(since: str | None) -> str:
    """Boss allowed a payment past the 1-year date (since 13 Sep 2027)"""
    return f"{PAST_YEAR_REASON} (since {change_value('pawn_date', since)})"


CANCELLED_CHIP = "Cancelled"
CANCEL_LOG = "{type} of {total} Ks cancelled: given back to the customer"
CANCEL_LOG_LINE = "; the boss crosses out its line on the receipt"
CANCEL_LOG_ITEM = "; the item goes back in its box"


# ------------------------------------------------------------ payments taken on paper (stage 6, 25 Nov 2026)

PAPER_LINK = "Enter payments taken on paper…"
PAPER_LINK_HINT = "From the paper sheet, after the PC was off: each on its own day."
PAPER_TITLE = "Payments taken on paper"
PAPER_HINT = (
    "The payments written on the paper sheet while the PC was off. Each is worked out with its own day's rules, "
    "checked against the amount written, and saved on that day, marked \"Entered later from paper\". For one "
    "item, enter them in date order."
)
PAPER_DAY_CAPTION = "Day on the sheet"
PAPER_USE_DAY = "Enter this day's payments"
PAPER_CHANGE_DAY = "Change day"
PAPER_DAY_TITLE = "Taken on paper on {date}"
PAPER_DAY_OK_BY = "The boss's OK: {by}"
ACTION_PAPER_DAY = "Enter payments taken on paper on {date}"
PAPER_NO_DAY = "Type the day written on the sheet."
PAPER_FUTURE = "{date} is after today. Check the date on the sheet."
PAPER_DAY_NEEDS_PASSWORD = "Type the boss password to enter this day's payments."
PAPER_ITEM_CAPTION = "Item number"
PAPER_FIND = "Find"
PAPER_NO_ITEM = "Type the item number written on the sheet."
PAPER_NOT_FOUND = "No loan has the item number {code}. Check the sheet."
PAPER_LOAN = "{name} · {code} · first line {line} · {status}"
PAPER_NOT_ACTIVE = "{code} is {status}: a payment on paper can't be entered for it. Check the sheet."
PAPER_KIND_CAPTION = "Taken on paper as"
PAPER_MONTHS_CAPTION = "Months paid"
PAPER_PAID_OFF_CAPTION = "Loan paid off"
PAPER_WRITTEN_CAPTION = "Amount written on the sheet"
PAPER_SAVE = "Save"
PAPER_PICK_KIND = "Choose Redeem, Renew or Partial payment, as written on the sheet."
PAPER_NO_MONTHS = "Type the months paid, as written on the sheet."
PAPER_NO_PAID_OFF = "Type the loan paid off, as written on the sheet."
PAPER_NO_WRITTEN = "Type the amount written on the sheet."
# Never the right total (25 Nov 2026): else a wrong amount typed once would give it
PAPER_NOT_AS_WRITTEN = (
    "This doesn't match {code}'s total on {date}. Nothing was saved. Check the item number, the type and the "
    "amount on the sheet."
)
PAPER_TRIES_OVER = " That is {n} times: the next try needs the boss's OK."
PAPER_NEEDS_OK = "{n} tries for {code} didn't match. Another try needs the boss's OK: he sees the difference on his phone."
PAPER_ASK_BOSS = "Ask the boss"
PAPER_RETRY_NEEDS_PASSWORD = "Type the boss password for another try."
# On his phone: the difference (25 Nov 2026); on the PC's screen: without the amounts
ACTION_PAPER_RETRY = ("Another try at {code}'s paper payment · {kind} of {date} · the sheet: {typed} Ks · "
                      "the total that day: {total} Ks · {n} didn't match")
ACTION_PAPER_RETRY_SHOWN = "Another try at {code}'s paper payment ({n} didn't match)"
PAPER_RATES_FROM_LOG = "The rates changed on {changed}: this partial payment uses the rates of {date} (from the change log)."
PAPER_RATES_UNKNOWN = ("The rates changed on {changed}, and the change log doesn't say what they were on {date}: this "
                       "partial payment uses today's rates. Check the new rate on the receipt.")
PAPER_OUT_OF_ORDER = "Enter the older paper payments for {code} first. It already has a payment saved on {newest}, after {date}."
PAPER_PAST_YEAR = "{code} was past its 1-year date on {date} (from {since}): it needs the boss's OK."
PAPER_ALLOW = "Boss allows this payment"
PAPER_FAILED = "Not saved: {reason}"
PAPER_SAVED = "Saved: {code} · {kind} · {total} Ks, on {date}, entered later from paper."
PAPER_DAY_TOTAL = "Paper payments for {date}: {n} · total {total} Ks"
PAPER_DAY_NONE = "Paper payments for {date}: none yet"
PAPER_ROW = "{code} · {name} · {kind} · {total} Ks"
PAPER_ENTERED = "Entered for this day"
PAPER_BACK = "Back to the Counter"
PAPER_CHIP = "From paper"
PAPER_WHEN = "On paper"
HISTORY_NEW_DATE_PAPER = "New date {date} · line written by hand on the receipt"
HISTORY_PARTIAL_PAPER = "Loan paid {paid} · now {amount} from {date} · line written by hand on the receipt"


def ok_by(how: str, by: str) -> str:
    """Who gave the boss's OK: on Boss's Samsung (Boss OK app); the password on Boss's Samsung; the password on the PC."""
    if how == "the app":
        return f"on {by} (Boss OK app)"
    if how == "password on the phone":
        return f"the password on {by}"
    return "the password on the PC"


def paper_line(t: Transaction) -> str:
    """Under a payment taken on paper (Reports, History, Excel): when it was entered, and the boss's OK."""
    entered = moment_text(datetime.fromisoformat(t.paper_entered_at)) if t.paper_entered_at else "–"
    return f"Entered later from paper · {entered} · the boss's OK: {t.paper_ok_by or '–'}"


def paper_when(t: Transaction, one_day: bool) -> str:
    """History's time for a payment taken on paper: "On paper" (that day's list), else its day."""
    return PAPER_WHEN if one_day else f"{calc.format_date(t.business_date)} · {PAPER_WHEN.lower()}"


def paper_log_text(what: str, old: str | None, new: str | None) -> str:
    """The change log: the boss's OK for a day's paper payments, and each one entered."""
    try:
        d = json.loads(new or "{}")
    except ValueError:
        d = {}
    if what == PAPER_DAY:
        day = calc.format_date(date.fromisoformat(old)) if old else "–"
        return f"the boss's OK to enter {day} ({d.get('by', '')})"
    if what == PAPER_RETRY:
        day = calc.format_date(date.fromisoformat(old)) if old else "–"
        return f"the boss allowed another try at the payment of {day} ({d.get('by', '')})"
    try:
        kind = ENGLISH.TYPE_NAMES[TxType(old)]  # the change log stays English
    except ValueError:
        kind = old or ""
    day = calc.format_date(date.fromisoformat(d["day"])) if d.get("day") else "–"
    if what == PAPER_MISMATCH:  # what was typed, never the total
        extra = (f" · {d['months']} months" if d.get("months") else "") + (
            f" · loan paid off {calc.format_ks(int(d['paid_off']))} Ks" if d.get("paid_off") else "")
        return f"{kind} of {day}{extra} · typed {calc.format_ks(int(d.get('typed') or 0))} Ks"
    return f"{kind} of {day} · {calc.format_ks(int(d.get('total') or 0))} Ks"


def cancelled_line(at: str | None, reason: str | None) -> str:
    """Under a cancelled payment (Reports, History): Cancelled at 10:32 AM · Wrong receipt"""
    when = clock_time(datetime.fromisoformat(at)) if at else ""
    return f"Cancelled at {when}" + (f" · {reason}" if reason else "")


def cancel_log_text(old: str | None, new: str | None) -> str:
    """The change log (spec 3.15): Redeem of 1,545,000 Ks cancelled: given back to the customer; the item…"""
    try:
        d = json.loads(new or "{}")
    except ValueError:
        d = {}
    try:
        kind = ENGLISH.TYPE_NAMES[TxType(old)]  # the change log stays English
    except ValueError:
        kind = old or ""
    text = CANCEL_LOG.format(type=kind, total=calc.format_ks(int(d.get("total") or 0)))
    if d.get("line_written"):
        text += CANCEL_LOG_LINE
    if d.get("put_back"):
        text += CANCEL_LOG_ITEM
    return text


def change_text(what: str, old: str | None, new: str | None) -> str:
    """Address: 56 Bogyoke Rd → 56 Bogyoke Road, Pabedan"""
    name = LOG_WHAT.get(what, what)
    if what == "password":
        return HISTORY_PASSWORD_CHANGED
    if what in ("restore", "restore_phone"):
        return f"{name}: {new}"
    if what == "late_entry":
        return f"{name}: {late_entry_text(old, new)}"
    if what == "past_forfeit_payment":
        return past_year_text(old)
    if what == "payment_cancelled":
        return f"{name}: {cancel_log_text(old, new)}"
    if what in (PAPER_DAY, PAPER_PAYMENT, PAPER_MISMATCH, PAPER_RETRY):
        return f"{name}: {paper_log_text(what, old, new)}"
    if what == "add_money_cancelled":
        return f"{name}: {add_cancel_text(old, new)}"
    if what == PHONE_LOG:
        return f"{PHONE_LOG_WHAT.get(old, name)}: {phone_log_text(old, new)}"
    if what == FETCH_LOG:
        return f"{name}: {fetch_log_text(old, new)}"
    if what == SUMMARY_LOG:
        return f"{name}: {closing_log_text(old, new)}"
    if what == COPY_LOG:
        return f"{name}: {copy_log_text(old, new)}"
    return f"{name}: {change_value(what, old)} → {change_value(what, new)}"


# ------------------------------------------------------------ history

TAB_HISTORY = "History"
HISTORY_TITLE = "History"
HISTORY_SEARCH = "Search by name or item code"
EVENT_NAMES = {
    EventKind.PAWN: "Pawned",
    EventKind.NIGHT_ENTRY: "Night entry",
    EventKind.REDEEM: "Redeem",
    EventKind.RENEW: "Renew",
    EventKind.PARTIAL: "Partial payment",
    EventKind.ADD_MONEY: "Add money",
    EventKind.GIVEN_BACK: "Given back",
    EventKind.FORFEIT: "Forfeit",
    EventKind.ADMIN: "Admin change",
    EventKind.LOST: "Lost receipt",
}
EVENT_FILTERS = {
    None: "All", EventKind.REDEEM: "Redeem", EventKind.RENEW: "Renew", EventKind.PARTIAL: "Partial",
    EventKind.ADD_MONEY: "Add money", EventKind.GIVEN_BACK: "Given back", EventKind.NIGHT_ENTRY: "Night entry", EventKind.FORFEIT: "Forfeit",
    EventKind.ADMIN: "Admin", EventKind.LOST: "Lost receipts",
}
HISTORY_DAY_COLUMNS = ("Time", "Type", "Customer", "What happened", "Collected")
HISTORY_LOAN_COLUMNS = ("When", "Type", "Customer", "What happened", "Collected")
HISTORY_TODAY = "Everything today"
HISTORY_ON = "Everything on {date}"
HISTORY_NAMES_AS_THEN = "Names, item codes and first lines are as they were at the time."
HISTORY_AS_THEN = f"{HISTORY_NAMES_AS_THEN} Click a row to see that loan's whole history."
NO_EVENTS = "Nothing happened on this day."
NO_EVENTS_MATCH = "Nothing on this day matches."
BACK_TO_DAY = "Back to {date}"
BACK_TO_SEARCH = "Back to the search"
BACK_TO_TABLE = "Back to the table"
ONE_DAY = "One day"
ALL_DAYS = "All days"
HISTORY_EVERY_DAY = "Every day"
HISTORY_SEARCH_ALL = "Search every day"
SEARCH_ALL_EMPTY = "Type a name or item code to search every day."
NOTHING_FOUND = "Nothing found on any day."
SEARCH_MORE = "Showing the newest {n}. Type more of the name or item code to find fewer."
XL_HISTORY_SEARCH_TITLE = "Pawn shop history · every day · “{text}”"
LOAN_HISTORY_HINT = "Everything that happened to this loan, oldest first, on every day."
HISTORY_LOAN_DETAIL = "First line {line} · {address}"
HISTORY_LOAN_NOW = " · {amount} Ks now"
HISTORY_SETTINGS = "Settings"
HISTORY_PASSWORD_CHANGED = "Password changed"
HISTORY_LOAN_DONE = "Loan paid {amount} · the loan is done"
HISTORY_NEW_DATE = "New date {date} · receipt No. {n} to the boss"
HISTORY_PARTIAL = "Loan paid {paid} · now {amount} from {date} · receipt No. {n} to the boss"
HISTORY_ADD_GIVE = "The boss gives {money} Ks · now {amount} at {rate} from {date}"
HISTORY_ADD_RECEIPT = "Receipt No. {n} to the boss"
HISTORY_ADD_LATER = "Interest paid later, from {date}"
HISTORY_GIVEN_BACK = "Receipt No. {n}{day} · the boss wrote {line}"
HISTORY_RECEIPT_DAY = " from {date}"
HISTORY_PAWNED = "Lent {amount} Ks at {rate} · typed in at Night entry"
HISTORY_SAVED = "Saved {loans} · {amount} Ks lent"
HISTORY_REASON = "Reason: {reason}"


def history_reason(changes: list[str], reason: str | None) -> str | None:
    """Reason: …, unless a change already says it (the boss's OK past the 1-year date)."""
    if not reason or any(change.startswith(reason) for change in changes):
        return None
    return HISTORY_REASON.format(reason=reason)


HISTORY_NO_RECEIPT = "Without the receipt · case {number}"
HISTORY_CASE_NO_LOAN = "{number} · no loan linked yet"
XL_HISTORY_SHEET = "History"
XL_HISTORY_TITLE = "Pawn shop history · {date}"
XL_HISTORY_COLUMNS = (
    "Time", "Type", "Customer", "Item code", "Address", "First line date", "First line amount",
    "Months", "Exact interest", "Interest", "Rounding", "Loan paid", "Total collected", "Lent",
    "New amount", "New date on the receipt", "Receipt No.", "Details",
)


def event_filter_label(kind: EventKind | None, n: int) -> str:
    """Given back (2)"""
    return f"{EVENT_FILTERS[kind]} ({n})"


def first_line_text(snapshot: Snapshot) -> str:
    """W-14 · Normal · first line 10 Sep 2026 · 455,000"""
    return f"{item_label(snapshot)} · first line {calc.paper_line(snapshot.first_line_date, snapshot.first_line_amount)}"


def add_money_lines(t: Transaction, receipt: int | None) -> list[str]:
    """History: interest now (or later) · The boss gives 500,000 Ks · now 1,500,000 at 3% from 20 Oct 2026."""
    paid = interest_text(t) if t.interest_collected is not None else HISTORY_ADD_LATER.format(
        date=calc.format_date(t.new_start_date)
    )
    give = HISTORY_ADD_GIVE.format(
        money=calc.format_ks(t.money_given or 0), amount=calc.format_ks(t.new_amount or 0),
        rate=calc.format_rate(t.new_rate) if t.new_rate is not None else "", date=calc.format_date(t.new_start_date),
    )
    return [paid, give] + ([HISTORY_ADD_RECEIPT.format(n=receipt)] if receipt is not None else [])


def interest_text(t: Transaction) -> str:
    """2 months · interest 27,300 → 27,500 (rounding +200)"""
    rounding = t.rounding_diff or Decimal(0)
    how = f"rounding {signed_ks(rounding)}" if rounding else "no rounding"
    return (
        f"{months_text(t.months_paid or Decimal(0))} · interest {calc.format_ks(t.interest_exact or Decimal(0))}"
        f" → {calc.format_ks(t.interest_collected or 0)} ({how})"
    )


def receipt_day(receipt_day: date, day: date) -> str:
    """ from 20 Oct 2026, when the receipt went to the boss on another day"""
    return HISTORY_RECEIPT_DAY.format(date=calc.format_date(receipt_day)) if receipt_day != day else ""


def history_file_name(day: date, sample: bool) -> str:
    """pawnshop_history_2026-10-21.xlsx"""
    return f"pawnshop_{'SAMPLE_' if sample else ''}history_{day.isoformat()}.xlsx"


def history_search_file_name(today: date, sample: bool) -> str:
    """All days: pawnshop_history_all_days_2026-10-21.xlsx"""
    return f"pawnshop_{'SAMPLE_' if sample else ''}history_all_days_{today.isoformat()}.xlsx"


# ------------------------------------------------------------ history: table (spec 6.8)

DIARY = "Diary"
TABLE = "Table"
RECORDS_HINT = "Every loan and payment, read-only. Click a heading to sort. Double-click a row to see that loan's history."
RECORD_LISTS = {"loans": "Loans", "payments": "Payments"}
RECORDS_SEARCH = "Name or item code"
RATES_ALL = "All rates"
DATE_FROM = "From"
DATE_TO = "To"
ANY_DATE = "Any date"
CLEAR_DATES = "Clear dates"
LOAN_TABLE_COLUMNS = (
    "Pawn date", "Item code", "Customer", "Address", "Item", "Original", "Now", "Status", "Closed",
)
PAYMENT_TABLE_COLUMNS = ("Date", "Type", "Customer", "Item code", "Interest", "Loan paid", "Collected", "Lent", "Note")
CHOICE_ALL = "All"
STATUS_NAMES = {Status.ACTIVE: CHIP_ACTIVE, Status.DONE: CHIP_DONE, Status.FORFEITED: CHIP_FORFEITED}
RECORDS_SORTED = "{rows} · sorted by {column}, {direction}"
SORT_DIRECTIONS = {  # (ascending, descending)
    "date": ("oldest first", "newest first"),
    "amount": ("smallest first", "largest first"),
    "text": ("A to Z", "Z to A"),
    "code": ("lowest year and number first", "highest year and number first"),
}
RECORDS_EMPTY = {"loans": "No loans match.", "payments": "No payments match."}
RECORDS_DATES_BACKWARDS = "The From date is after the To date."
RECORDS_TOO_MANY = (
    "That is {rows}, more than one Excel sheet can hold (1,000,000). "
    "Choose a shorter date range, then export again."
)
RECORDS_TOO_MANY_TITLE = "Too many rows for Excel"
EXPORTING = "Exporting {n} rows to Excel…"
EXPORT_CANCELLED = "Export cancelled. No file was saved."
XL_RECORDS_SHEETS = {"loans": "Loans", "payments": "Payments"}
XL_RECORDS_TITLES = {"loans": "Pawn shop loans", "payments": "Pawn shop payments"}
XL_PAYMENT_TABLE_COLUMNS = (
    "Date", "Saved at", "Type", "Customer", "Item code", "Address", "First line date", "First line amount",
    "Months paid", "Rate", "Exact interest", "Interest", "Rounding", "Loan paid", "Total collected", "Lent",
    "New amount", "New date on the receipt", "Note",
)


def record_rows(which: str, n: int) -> str:
    """1 loan / 12,345 payments"""
    noun = {"loans": ("loan", "loans"), "payments": ("payment", "payments")}[which][n != 1]
    return f"{n:,} {noun}"


def record_choice_label(choice: Status | TxType | None, n: int) -> str:
    """Active (12) / Partial payment (3) / All (40)"""
    if choice is None:
        name = CHOICE_ALL
    elif isinstance(choice, Status):
        name = STATUS_NAMES[choice]
    else:
        name = TYPE_NAMES[choice]
    return f"{name} ({n:,})"


def record_rate_label(special: bool, n: int) -> str:
    """All rates (40) / Special rate (3)"""
    return f"{SPECIAL_RATE if special else RATES_ALL} ({n:,})"


def record_item_type_label(item_type: ItemType | None, n: int) -> str:
    """Small box (12) / All (40)"""
    return f"{CHOICE_ALL if item_type is None else ITEM_TYPE_NAMES[item_type]} ({n:,})"


def records_filter_text(
    start: date | None, end: date | None, choice: Status | TxType | None, text: str, item_type: ItemType | None = None,
    special: bool = False,
) -> str:
    """The Excel file's line under the title: what the list was filtered by."""
    parts = []
    if start and end:
        parts.append(f"{calc.format_date(start)} to {calc.format_date(end)}")
    elif start:
        parts.append(f"From {calc.format_date(start)}")
    elif end:
        parts.append(f"Up to {calc.format_date(end)}")
    else:
        parts.append("Every date")
    if choice is not None:  # Excel is in English
        parts.append(ENGLISH.STATUS_NAMES[choice] if isinstance(choice, Status) else ENGLISH.TYPE_NAMES[choice])
    if item_type is not None:
        parts.append(ENGLISH.ITEM_TYPE_NAMES[item_type])
    if special:
        parts.append(SPECIAL_RATE)
    if text.strip():
        parts.append(f"Name or item code: “{text.strip()}”")
    return " · ".join(parts)


def records_file_name(which: str, today: date, sample: bool) -> str:
    """pawnshop_payments_2026-10-21.xlsx"""
    return f"pawnshop_{'SAMPLE_' if sample else ''}{which}_{today.isoformat()}.xlsx"


# ------------------------------------------------------------ about, authorship

ABOUT_VERSION = "Version {version}"
MADE_BY = "Made by {author}"
LICENSED_TO = "Licensed to: {shop}"
NO_SHOP_NAME = "not set yet (Admin → Shop name)"
CLOSE = "Close"
XL_CREDIT = f"Made with {about.APP_NAME} {about.VERSION} by {about.AUTHOR} · {about.COPYRIGHT}"
LARGE_TITLE = "Large amounts"
LARGE_HINT = (
    "Night entry asks “Is it right?” before adding a loan above this amount, so a typing slip "
    "(an extra 0) is caught before it is written on the item."
)
LARGE_FIELD = "Ask for amounts over"
LARGE_SAVE = "Save"
LARGE_NOT_AMOUNT = "Type an amount, e.g. 20,000,000."
LARGE_SAVED = "Saved. It is in the change log."
LARGE_REASON = "Set in Admin"
LARGE_QUESTION = "This amount is very large: {amount} Ks. Is it right?"
LARGE_DETAIL = "The app asks for amounts over {limit} Ks (Admin → Large amounts)."
LARGE_YES = "Yes, add it"
LARGE_NO = "No, change it"

SCREENS_TITLE = "Screens"
SCREENS_HINT = (
    "Which screen shows the Boss screen and which shows the Customer screen. The Counter stays on the main "
    "screen. An open window moves at once, and this computer remembers it."
)
SCREENS_BOSS = "Boss screen shows on"
SCREENS_CUSTOMER = "Customer screen shows on"
SCREEN_NORMAL_WINDOW = "A normal window"
SCREENS_ONE = "Only the main screen is connected, so both open as normal windows."
SCREENS_TWO = "One other screen is connected, so only one of them can have it. The other opens as a normal window."


def screen_label(number: int, name: str, width: int, height: int) -> str:
    """Screen 2 · DELL P2419H · 1920 × 1080"""
    return f"Screen {number} · {name} · {width} × {height}"


APP_SIZE_FIELD = "App size"
# The name on each of repo.APP_SIZES' buttons: Admin offers what APP_SIZES holds, in its order, so
# the buttons and what the records accept are one list (a size taken off it goes from both).
APP_SIZE_NAMES = {APP_SIZE_FIT: "Fit to screen", "100": "100%", "90": "90%", "80": "80%", "75": "75%", "67": "67%"}
APP_SIZE_HINT = (
    "How large the main window's text and buttons are drawn. Fit to screen draws it smaller only when "
    "this screen has less room than the app needs ({width} × {height}), as on a laptop at 150%. "
    "The Boss screen and Customer screen keep their size. To change it, the app starts again by itself."
)


def app_size_looks(own: int, fit: int) -> str:
    """Under the choices: what each looks like on this screen (11 Dec 2026). `own`: the screen's own
    scale (Windows' 125%); `fit`: what Fit to screen gives here.
    Windows is at 125% on this screen. … 80%: looks like 100%. …"""
    lines = [f"Windows is at {own}% on this screen." if own != 100 else "Windows is at 100% on this screen."]
    for choice in APP_SIZES:
        name = APP_SIZE_NAMES[choice]
        percent = fit if choice == APP_SIZE_FIT else int(choice)
        looks = round(own * percent / 100)
        if percent > fit:
            what = "too big for this screen: its right side and bottom are cut off."
        elif percent == 100:
            what = f"as big as Windows makes it ({own}%)." if own != 100 else "as big as Windows makes it."
        else:
            what = f"looks like {looks}%."
        lines.append(f"{name} ({percent}% here): {what}" if choice == APP_SIZE_FIT else f"{name}: {what}")
    return "\n".join(lines)


# Changing the size: the app starts again by itself (11 Dec 2026)
SIZE_NOT_CHANGED_TITLE = "Size not changed yet"
SIZE_RESTART_TITLE = "Change the size"
SIZE_CHANGED = "Size changed to {size}"
RESTART_OTHER_RECORDS = (
    "The app started again with other records ({found}), not the ones it had open ({wanted}). "
    "Nothing was opened. Open the app from the desktop icon."
)

# One copy at a time (14 Dec 2026): the desktop icons' names, as staff see them
ICON_PRACTICE = "Pawn Shop (practice)"
ICON_REAL = "Pawn Shop"
OTHER_COPY_OPEN = "{open} is open. Close it first, then open {wanted}."
ALREADY_OPEN_NOT_ANSWERING = (
    "Pawn Shop is already open but isn't answering. Wait a minute; if it still doesn't answer, "
    "end it in Task Manager or restart the laptop."
)
OPEN_COUNTER_LOAN = "Counter: {name}'s loan is open."
OPEN_COUNTER_SEARCH = "Counter: a search is typed."
OPEN_COUNTER_STRIP = "Counter: a receipt for the boss is being answered."
OPEN_COUNTER_PAPER = "Counter: payments taken on paper are being entered."
OPEN_NIGHT_TYPING = "Night entry: a loan is being typed."
OPEN_LOST = "Lost receipts: a search, a case or a step is being typed."
OPEN_ADMIN_EDIT = "Admin → Edit a loan: changes not saved."
OPEN_ADMIN_PHONE = "Admin → Boss's phones: a phone is being added."
OPEN_BOSS_ASKED = "The boss's phone is being asked to OK something."


def open_night_unsaved(n: int) -> str:
    return f"Night entry: {n} loan{'' if n == 1 else 's'} not saved."


def open_money_to_count(n: int) -> str:
    return f"Money to count: {n} waiting to be counted."


def finish_first(things: list[str]) -> str:
    """Not changed yet. Finish these first: …"""
    return "Not changed yet. Finish these first, then choose the size again:\n\n" + "\n".join(f"• {thing}" for thing in things)


def size_restart_question(size: str) -> str:
    return (f"The app starts again now at {size}.\n\n"
            "If the app doesn't open again by itself, open it from the desktop icon.")


def app_size_now(percent: int | None, room: tuple[int, int] | None, saved: str, started_with: str) -> str:
    """Now 93% (room on this screen at 100%: 1280 × 649). 100% from the next start."""
    if percent is None:
        now = "Now as this computer sets it (QT_SCALE_FACTOR or QT_SCREEN_SCALE_FACTORS), so this choice does nothing."
    elif room is None:
        now = f"Now {percent}%."
    else:
        now = f"Now {percent}% (room on this screen at 100%: {room[0]} × {room[1]})."
    if saved == started_with:
        return now
    return f"{now} {APP_SIZE_NAMES[saved]} from the next start."


WORDS_FIELD = "Words"
WORDS_NAMES = {"burmese": "Burmese", "english": "English"}
WORDS_HINT = (
    "Burmese shows the shop's Burmese words (tabs, buttons, chips and the rest on the list); English shows "
    "English everywhere, for help from abroad. Boss OK, Excel and the change log are always in English. "
    "A change applies the next time the app starts."
)


def words_now(shown: str, saved: str) -> str:
    """Now Burmese. English from the next start."""
    now = f"Now {WORDS_NAMES[shown]}."
    return now if saved == shown else f"{now} {WORDS_NAMES[saved]} from the next start."


SHOP_TITLE = "Shop name"
SHOP_HINT = "The shop this copy of the app is licensed to. About shows it as “Licensed to”, and the Customer screen shows it when nothing is waiting."
SHOP_FIELD = "Shop name"
SAVE_SHOP = "Save shop name"
SHOP_EMPTY = "Type the shop's name."
SHOP_SAVED = "Saved. It is in the change log."
SHOP_REASON = "Set in Admin"

# The start-up intro (the Axora brand, design/axora/): kept in English, as designed.
INTRO_WORD = "AXORA"
INTRO_TAGLINE = "Beyond the ordinary."  # shown in capitals
INTRO_TOP_LEFT = "AXORA — EMERGENCE"
INTRO_TOP_RIGHT = "A MOMENT OF POSSIBILITY."
INTRO_BOTTOM_LEFT = "INDEPENDENTLY IMAGINED."
INTRO_VERSION = f"V{about.VERSION}"
INTRO_NAME = "Axora intro: click or press any key to skip"

# ------------------------------------------------------------ boss screen

BOSS_WINDOW_TITLE = "Boss screen · Receipts to write (F11: full screen)"
BOSS_TITLE = "Receipts to write"
BOSS_SUBTITLE = "Write the line on each receipt, then hand it back to the pawn counter."
BOSS_WAITING = "{n} waiting"
BOSS_ALL_DONE = "All done"
BOSS_EMPTY = "Nothing to write right now"
BOSS_EMPTY_HINT = "New receipts appear here as soon as the counter collects a renewal or partial payment."
BOSS_FIRST_LINE = "First line on the paper"
BOSS_WRITE_THIS = "Write this line"
BOSS_NEWEST = "Newest"
# The boss's OK asked on his phone (spec 6.3, 6.12): no QR code here, nothing on the Customer screen.
BOSS_ASK_TITLE = "Waiting for your OK on your phone"
BOSS_ASK_LEFT = "{time} left"

# ------------------------------------------------------------ errors

ERROR_TITLE = "Something went wrong"
UNEXPECTED_ERROR = (
    "Something went wrong. If you were collecting money, check the loan again "
    "before collecting a second time.\n\nThe details were saved in:\n{log}\n\n"
    "Please tell the boss."
)
NO_SAMPLE_DATABASE = (
    "There is no sample database yet. Create it first with:\n"
    "python scripts/seed_sample_data.py"
)
DATABASE_TOO_NEW = (
    "This database was made by a newer version of the app. "
    "Please install the newer version."
)
DATABASE_IS_SAMPLE = "The real database is marked as sample data. Please tell the boss."
DATABASE_NO_COPY = (
    "This new version of the app must save a copy of the records before it updates them, "
    "and it could not. Nothing was changed. Check that the PC has free space, then start "
    "the app again. If it happens again, please tell the boss."
)


# ------------------------------------------------------------ helpers


def months_text(months: Decimal) -> str:
    """1 month, 2 months, 1½ months, ½ month, 0 months"""
    return f"{calc.format_months(months)} {'month' if 0 < months <= 1 else 'months'}"


def _days_text(days: int) -> str:
    return f"{days} {'day' if days == 1 else 'days'}"


def time_passed(owed: MonthsOwed) -> str:
    """1 month 11 days"""
    if owed.reason is MonthsReason.PAID_AHEAD:
        return NOT_STARTED
    if owed.whole_months == 0:
        return _days_text(owed.leftover_days)
    text = months_text(Decimal(owed.whole_months))
    return f"{text} {_days_text(owed.leftover_days)}" if owed.leftover_days else text


def months_reason(owed: MonthsOwed, start: date) -> str:
    return MONTHS_REASONS[owed.reason].format(date=calc.format_date(start))


def renew_option_label(option: RenewOption) -> str:
    """1 month · 2 months · all · All 1½ months"""
    whole = option.months == option.months.to_integral_value()
    if option.is_all and not whole:
        return f"All {months_text(option.months)}"
    text = months_text(option.months)
    return f"{text} · all" if option.is_all else text


def rounding_text(interest: Interest) -> tuple[str, str]:
    """The rounding chip next to the interest: (text, chip colour)."""
    amount = calc.format_ks(abs(interest.difference))
    if interest.direction is RoundingDirection.UP:
        return f"Rounded up {amount}", "warning"
    if interest.direction is RoundingDirection.DOWN:
        return f"Rounded down {amount}", "info"
    return "No rounding needed", "neutral"


def rounding_total_text(interest: Interest) -> tuple[str, str]:
    """The rounding chip under the total: (text, chip colour)."""
    amount = calc.format_ks(abs(interest.difference))
    if interest.direction is RoundingDirection.UP:
        return f"Interest rounded up {amount} Ks", "warning"
    if interest.direction is RoundingDirection.DOWN:
        return f"Interest rounded down {amount} Ks", "info"
    return "No rounding needed", "neutral"


# ------------------------------------------------------------ lost receipts (spec 3.10)

LOST_TITLE = "Lost receipts"
LOST_HINT = (
    "Find the loan of a customer who lost the receipt. Start a case only when the shop "
    "wants to follow it: then the Counter blocks the receipt until the case is closed."
)
FIND_LOAN_TITLE = "Find a loan without the receipt"
FIND_LOAN_HINT = "Type what the customer says. Every detail helps; none is needed."
ITEM_NOTE = "What item is it?"
ITEM_PLACEHOLDER = "e.g. gold chain"
CLEAR_SEARCH = "Clear"
POSSIBLE_LOANS = "Possible loans"
START_CASE = "Start a case"
START_CASE_NO_LOAN = "Start a case without a loan"
START_CASE_TITLE = "Start case {number}"
START_FOR_LOAN = "For loan {code} · first line {line}. While the case is open, the Counter blocks its receipt."
START_NO_LOAN = "No loan yet: the case keeps looking for it."
START_NEEDS_NAME_ADDRESS = "Type the customer's name and address above to start a case."
CASES = "Cases"
CASES_DUE = "Cases · {n} due back today"
CASES_TITLE = "Cases"
CASES_HINT = "The customers the shop is following. A case's loan can't be paid at the Counter while it is open."
FIND_A_LOAN = "Find a loan"
ALL_CASES = "All cases"
CASE_LISTS = {"due": "Due back today ({n})", "open": "Open ({n})", "closed": "Closed ({n})"}
CASE_SEARCH = "Name, address, item or case number"
NO_CASES_DUE = "Nobody is due back today."
NO_CASES = "No cases here."
NO_CASES_MATCH = "No cases match “{text}”."
CASE_STATUS = {
    CaseStatus.SEARCHING: "Looking for the loan",
    CaseStatus.FOUND: "Loan found",
    CaseStatus.PROOF: "Proof recorded · ready to redeem",
    CaseStatus.REDEEMED: "Redeemed without receipt",
    CaseStatus.RECEIPT_FOUND: "Receipt found",
    CaseStatus.NOT_FOUND: "Not found",
    CaseStatus.MARKED: "Marked lost in Admin",
}
CASE_LOAN = "Loan {code} · first line {line}"
CASE_NO_LOAN = "Loan not found yet"
CASE_ITEM = "Item: {item}"
CASE_NO_LOAN_CLOSED = "No loan linked"
CASE_OPENED = "Opened {date}"
CASE_COME_BACK = "Come back: {date}"
CASE_COME_BACK_TODAY = "Come back: today"
CASE_OVERDUE = "Overdue since {date}"
CASE_META = "Opened {opened} · {state}"
META_DUE_TODAY = "Due back today"
META_COME_BACK = "Come back {date}"

# Find a loan, start a case
CASE_NAME = "Name"
CASE_ADDRESS = "Address"
CASE_PHONE = "Phone (optional)"
NAME_PLACEHOLDER = "e.g. U Mya"
ADDRESS_PLACEHOLDER = "Street, township"
PHONE_PLACEHOLDER = "09 ..."
REMEMBERS_TITLE = "What they remember"
REMEMBERS_HINT = "Leave a box empty if they don't know. Dates close to what they say also match."
TOLD_ORIGINAL_DATE = "Original date"
TOLD_ORIGINAL_AMOUNT = "Original amount (Ks)"
TOLD_RENEW_DATE = "Renew date"
TOLD_NEW_AMOUNT = "New amount (Ks)"
RENEW_DATE_PLACEHOLDER = "If they renewed"
NEW_AMOUNT_PLACEHOLDER = "After a partial payment"
COME_BACK_ON = "Come back on"
COME_BACK_HINT = "7 days from today. Change it if needed."
MATCHES_HINT = "Updates as you type, most matching details first. Ticks show which details match."
MATCHES_WAITING = "Type the name, address, item or amount to see the possible loans."
NO_MATCHES_SEARCH = "No loan matches. You can still start a case and keep looking."
HITS = {
    Hit.NAME: "✓ name", Hit.ADDRESS: "✓ address", Hit.ITEM: "✓ item", Hit.AMOUNT: "✓ amount", Hit.DATE: "✓ date",
}
MATCH_FIRST = "First line: {line}"
MATCH_NOW = "Now {amount}, counting from {date}"
THIS_IS_THE_LOAN = "This is the loan"
CHOSEN = "Chosen"
ALREADY_DONE = "Already done"
IN_CASE = "In case {number}"
SAVE_CASE = "Save case {number}"
CANCEL = "Cancel"
NEEDS_NAME_ADDRESS = "Type at least the name and the address."
CASE_DATE_FUTURE = "{field} can't be after today."
COME_BACK_PAST = "The come-back date can't be before today."

# One case
TOLD_TITLE = "What the customer told us"
TOLD_PHONE = "Phone"
TOLD_ITEM = "Item"
EDIT_CASE = "Edit"
EDIT_CASE_TITLE = "Edit the case"
EDIT_CASE_HINT = "Correct what the customer told us, or the come-back date. Each change goes in the case's history."
TOLD_AMOUNT = "{amount} Ks"
UNKNOWN = "—"
THE_LOAN = "The loan"
LOAN_FIRST = "First line on the receipt: {line}"
BLOCK_NOTE = (
    "The Counter blocks this receipt while the case is open. "
    "If anyone brings it in, staff see a warning and can't collect money."
)
REDEEMED_NOTE = (
    "Redeemed without receipt on {date}. The old receipt is no longer valid; "
    "if it shows up, the Counter shows this case."
)
CASE_MATCHES = "Not found yet. Possible matches from what the customer told us:"
NO_LOAN_LINKED = "No loan was linked to this case."
NO_MATCHES_CASE = "No matches. Ask for more details at the next visit."
VISITS_TITLE = "Visits"
NEXT_REDEEM_TITLE = "Next step"
NEXT_REDEEM_TEXT = (
    "When the customer brings proof, the shop checks it on paper. "
    "Then redeem without the receipt here: it needs the boss's password."
)
REDEEM_NO_RECEIPT = "Redeem without receipt"
VISIT_TITLE = "Record a visit"
VISIT_HINT = "Write what happened today and when the customer should come back. No password needed."
VISIT_NOTE = "What happened"
VISIT_PLACEHOLDER = "e.g. Came back. Receipt still lost. Asked for the village head letter and ID card."
SAVE_VISIT = "Save visit"
VISIT_NEEDS_NOTE = "Write what happened at this visit."
OTHER_TITLE = "Other"
RECEIPT_FOUND_TEXT = (
    "The customer found the receipt after all. Cancelling the lost receipt closes the case, with the boss's OK; "
    "the loan is as it was, and the Counter works normally again."
)
RECEIPT_FOUND = "Cancel lost receipt"
NOT_FOUND_TEXT = "No matching loan after the visits. Closes the case."
CLOSE_NOT_FOUND = "Close as not found"
FOUND_QUESTION = "Cancel the lost receipt {number}?"
FOUND_DETAIL = (
    "Only once the customer has the receipt again. This closes {number} and removes the block on the Counter; "
    "the loan is exactly as it was. The boss says OK, because the block also protects a receipt that was stolen."
)
FOUND_DETAIL_NO_LOAN = "Only once the customer has the receipt again. This closes {number}."
FOUND_LINE_MATCHES = "The receipt's first line matches the loan: {line}"
FOUND_HAS_RECEIPT = "The customer has the receipt again"
FOUND_NEEDS_TICK = "Check the receipt's first line, then tick it."
FOUND_REASON = "Why"
FOUND_REASON_DEFAULT = "Receipt found"
FOUND_NEEDS_REASON = "Say why the lost receipt is cancelled."
YES_RECEIPT_FOUND = "Cancel lost receipt"
NOT_FOUND_QUESTION = "Close {number} as not found?"
NOT_FOUND_DETAIL = "Use this when no matching loan exists. Needs the password."
NOT_FOUND_DETAIL_PHONE = "Use this when no matching loan exists. The boss approves it on his phone."
PASSWORD_TO_CLOSE = "Type the password to close the case."
PROOF_CHECKED = "Proof checked on paper"
REDEEM_NOTE = "Note (optional)"
REDEEM_NOTE_PLACEHOLDER = "e.g. Village head letter and ID card seen"
REDEEM_NEEDS_TICK = "Tick “Proof checked on paper” once the shop has checked it."
REDEEM_SAME = "Same calculation as a normal redeem"
ROW_LOAN = "Loan"
LOAN_LINE = "{code} · {amount} Ks at {rate}"
PASSWORD_TO_REDEEM = "Type the password to redeem."
DONE_TITLE = "Saved. Redeemed without receipt."
DONE_COLLECTED = "Collected {total} Ks from {name} ({number})."
KEEP_PAWNED = (
    "If the customer wants to keep the gold pawned, make a new pawn with today's date "
    "and a new receipt, and enter it at Night entry tonight."
)
KEEP_PAPERS = "Keep the proof papers with the paper book, marked {number}."
BACK_TO_CASES = "Back to all cases"
CLOSED_REDEEMED = (
    "On {date} · collected {total} Ks. If the old receipt shows up, the Counter shows this case and blocks it. "
    "This case can't be cancelled: the item was given out without the receipt. Any correction is made in Admin."
)
CLOSED_RECEIPT_FOUND = "Closed on {date}. The customer found the receipt, so the Counter works normally."
CLOSED_NOT_FOUND = "Closed on {date}. No matching loan was found."
CLOSED_MARKED = "Marked as lost in Admin on {date}, before the Lost receipts tab. Nothing is blocked."

# Each step, in the Visits list and in History
STEP_OPENED = "Case opened. Remembers {told}. Come back {date}."
STEP_OPENED_NOTHING = "Case opened. Does not remember the date or amount. Come back {date}."
STEP_ITEM = " Item: {item}."
STEP_LINKED = "Loan {code} linked to this case. The Counter now blocks this receipt."
STEP_VISIT = "{note} Come back {date}."
STEP_PROOF = "Proof recorded: ID {id}, village head letter from {head}, {village}, dated {date}. Signed in the paper book."
STEP_NAME_REASON = " Name differs from the loan because: {reason}"
STEP_EDITED = "Case edited: {changes}."
STEP_REDEEMED = "Redeemed without receipt. Collected {total} Ks. Item {code} released."
STEP_REDEEMED_PAPER = "Redeemed without receipt; proof checked on paper. Collected {total} Ks. Item {code} released."
STEP_NOTE = " Note: {note}"
EDIT_FIELD_NAMES = {
    "customer_name": "name", "address": "address", "phone": "phone", "item_note": "item",
    "told_original_date": "original date", "told_original_amount": "original amount",
    "told_renew_date": "renew date", "told_new_amount": "new amount", "come_back_on": "come back",
}
STEP_RECEIPT_FOUND = "The customer found the receipt. Case closed; the Counter works normally again."
STEP_LOST_CANCELLED = "Lost receipt cancelled, with the boss's OK: {note}. The loan is as it was; the Counter works normally again."
STEP_NOT_FOUND = "No matching loan found. Closed by the boss."
STEP_MARKED = "Marked as lost in Admin, before the Lost receipts tab. Note: {note}"

# On the Counter
LOST_BLOCK_TITLE = "This receipt was reported lost"
LOST_BLOCK_TEXT = (
    "Reported lost on {date} by {name} (case {number}). "
    "The case is still open, so this receipt can't be used at the counter."
)
LOST_BLOCK_DO = "Don't collect money. Keep the receipt and call the boss."
OLD_RECEIPT_TITLE = "Redeemed without the receipt on {date}"
OLD_RECEIPT_TEXT = (
    "Case {number} · ID: {name}, {id_number} · Village head letter from {head}, {village}, "
    "dated {date} · Signed in the paper book."
)
OLD_RECEIPT_TEXT_PAPER = "Case {number} · Proof checked on paper."
OLD_RECEIPT_DO = "This receipt is no longer valid. Keep it and tell the boss."
OPEN_CASE = "Open case {number}"

# On the Counter: an item past its 1-year date (spec 6.2)
PAST_YEAR_WARNING = "This item is past its 1-year date (since {date}). Tell the boss before taking money."
PAST_YEAR_ALLOW = "Boss allows this payment"
PAST_YEAR_ASK = "The boss's password allows this one payment, for this loan only."
PAST_YEAR_ALLOWED = "This item is past its 1-year date (since {date}). The boss allowed this payment."
PAST_YEAR_NEEDS_PASSWORD = "Type the password to allow the payment."
PAST_YEAR_NEXT = "Past its 1-year date: the boss allows the payment first."
PAST_YEAR_REASON = "Boss allowed a payment past the 1-year date"
ALLOW = "Allow"
PAST_YEAR_LOG = "Allowed · past since {date}"


def case_list_label(key: str, n: int) -> str:
    """Due back today (2)"""
    return CASE_LISTS[key].format(n=n)


def matches_count(n: int) -> str:
    """12 loans match"""
    return "1 loan matches" if n == 1 else f"{n:,} loans match"


def cases_button(due: int) -> str:
    """The Lost receipts page's way to the cases: Cases · 2 due back today"""
    return CASES_DUE.format(n=due) if due else CASES


def _told_values(told: dict) -> Told:
    """What they remembered, as an OPENED step kept it (ISO dates, whole kyat)."""
    day = lambda value: date.fromisoformat(value) if value else None  # noqa: E731
    return Told(
        original_date=day(told.get("told_original_date")), original_amount=told.get("told_original_amount"),
        renew_date=day(told.get("told_renew_date")), new_amount=told.get("told_new_amount"),
    )


def edit_value(field: str, value: object) -> str:
    """A case detail before or after an edit, as people read it."""
    if value is None or value == "":
        return "–"
    if field in ("told_original_date", "told_renew_date", "come_back_on"):
        return calc.format_date(date.fromisoformat(value))
    if field in ("told_original_amount", "told_new_amount"):
        return calc.format_ks(value)
    return str(value)


def edit_changes(note: str) -> str:
    """name U Mya → U Mya Win; come back 21 Oct 2026 → 25 Oct 2026"""
    changes = json.loads(note)
    return "; ".join(
        f"{EDIT_FIELD_NAMES.get(field, field)} {edit_value(field, old)} → {edit_value(field, new)}"
        for field, (old, new) in changes.items()
    )


def stamp_day(stamp: str) -> str:
    """'2026-10-07 14:05:00' -> 7 Oct 2026"""
    return calc.format_date(datetime.fromisoformat(stamp).date())


def told_text(told: Told) -> str:
    """original amount 455,000, renew date 5 Sep 2026 ("" if they remember nothing)"""
    parts = []
    if told.original_date:
        parts.append(f"original date {calc.format_date(told.original_date)}")
    if told.original_amount:
        parts.append(f"original amount {calc.format_ks(told.original_amount)}")
    if told.renew_date:
        parts.append(f"renew date {calc.format_date(told.renew_date)}")
    if told.new_amount:
        parts.append(f"new amount {calc.format_ks(told.new_amount)}")
    return ", ".join(parts)


def case_next_text(case: LostCase, today: date) -> tuple[str, bool]:
    """A case card's last line: (text, red?). Come back: 27 Oct 2026 / today / Overdue since ..."""
    if not case.is_open:
        return CLOSED.format(date=stamp_day(case.closed_at)), False
    if case.come_back_on == today:
        return CASE_COME_BACK_TODAY, True
    if case.come_back_on < today:
        return CASE_OVERDUE.format(date=calc.format_date(case.come_back_on)), True
    return CASE_COME_BACK.format(date=calc.format_date(case.come_back_on)), False


def case_meta(case: LostCase, today: date) -> tuple[str, bool]:
    """Opened 7 Oct 2026 · Due back today: (text, red?)"""
    if not case.is_open:
        state = CLOSED.format(date=stamp_day(case.closed_at))
    elif case.come_back_on == today:
        state = META_DUE_TODAY
    elif case.come_back_on < today:
        state = CASE_OVERDUE.format(date=calc.format_date(case.come_back_on))
    else:
        state = META_COME_BACK.format(date=calc.format_date(case.come_back_on))
    return CASE_META.format(opened=stamp_day(case.opened_at), state=state), case.due(today)


class IdNumber(Enum):
    """How much of an ID number a text shows."""

    FULL = "full"  # behind the password: History, or after "Show full ID"
    HIDDEN = "hidden"  # the Counter and Lost receipts: 12/KaMaYa(N)••••56
    NONE = "none"  # Excel never has ID numbers


def hidden_id_number(number: str) -> str:
    """12/KaMaYa(N)123456 → 12/KaMaYa(N)••••56: the last long number keeps only its
    last two digits. An ID without one keeps only its last two characters."""
    runs = [run.span() for run in re.finditer(r"\d{3,}", number)]
    start, end = runs[-1] if runs else (0, len(number))
    keep = max(end - 2, start)
    return number[:start] + "•" * (keep - start) + number[keep:]


def proof_id(case: LostCase, id_number: IdNumber = IdNumber.HIDDEN) -> str:
    """U Mya (12/KaMaYa(N)••••56), with the full number, or only the name."""
    proof = case.proof
    if id_number is IdNumber.NONE:
        return proof.id_name
    number = proof.id_number if id_number is IdNumber.FULL else hidden_id_number(proof.id_number)
    return f"{proof.id_name} ({number})"


def step_text(
    step: LostStep, case: LostCase, loan_code: str | None, total: int | None, id_number: IdNumber = IdNumber.HIDDEN
) -> str:
    """What happened at one step of a case (`total`: the money of a redeem without the receipt)."""
    kind = step.step
    come_back = calc.format_date(step.come_back_on) if step.come_back_on else ""
    if kind is CaseStep.OPENED:
        # What they said then (kept with the step since 16 Nov 2026), however the case was edited later.
        opened = json.loads(step.note) if step.note else {"told": None, "item": None}
        told = told_text(_told_values(opened["told"]) if opened["told"] is not None else case.told)
        text = STEP_OPENED.format(told=told, date=come_back) if told else STEP_OPENED_NOTHING.format(date=come_back)
        return text + (STEP_ITEM.format(item=opened["item"]) if opened["item"] else "")
    if kind is CaseStep.EDITED:
        return STEP_EDITED.format(changes=edit_changes(step.note))
    if kind is CaseStep.LINKED:
        return STEP_LINKED.format(code=loan_code)
    if kind is CaseStep.VISIT:
        note = step.note if step.note.endswith((".", "!", "?", "။")) else f"{step.note}."
        return STEP_VISIT.format(note=note, date=come_back)
    if kind is CaseStep.PROOF:
        proof = case.proof
        text = STEP_PROOF.format(
            id=proof_id(case, id_number), head=proof.village_head, village=proof.village,
            date=calc.format_date(proof.letter_date),
        )
        return text + (STEP_NAME_REASON.format(reason=proof.name_reason) if proof.name_reason else "")
    if kind is CaseStep.REDEEMED:
        # Before 16 Nov 2026 the proof was recorded as a step of its own; since, it is checked on paper.
        template = STEP_REDEEMED if case.proof is not None else STEP_REDEEMED_PAPER
        text = template.format(total=calc.format_ks(total or 0), code=loan_code)
        return text + (STEP_NOTE.format(note=step.note) if step.note else "")
    if kind is CaseStep.RECEIPT_FOUND:  # since 24 Nov 2026 with the boss's OK and why (spec 3.10)
        return STEP_LOST_CANCELLED.format(note=step.note.rstrip(".")) if step.note else STEP_RECEIPT_FOUND
    if kind is CaseStep.NOT_FOUND:
        return STEP_NOT_FOUND
    return STEP_MARKED.format(note=step.note or "–")


def closed_text(case: LostCase, total: int | None) -> tuple[str, str]:
    """A closed case's title and line."""
    day = stamp_day(case.closed_at)
    if case.status is CaseStatus.REDEEMED:
        return CASE_STATUS[case.status], CLOSED_REDEEMED.format(date=day, total=calc.format_ks(total or 0))
    if case.status is CaseStatus.RECEIPT_FOUND:
        return CASE_STATUS[case.status], CLOSED_RECEIPT_FOUND.format(date=day)
    if case.status is CaseStatus.NOT_FOUND:
        return CASE_STATUS[case.status], CLOSED_NOT_FOUND.format(date=day)
    return CASE_STATUS[case.status], CLOSED_MARKED.format(date=day)


def lost_event_text(event: Event, id_number: IdNumber) -> str:
    """History: one step of a case. LR-12: Case opened. Remembers original amount 455,000. ..."""
    code = item_label_en(event.snapshot) if event.snapshot else None  # in an English sentence
    total = event.transaction.total_paid if event.transaction else None
    return f"{event.case.number}: {step_text(event.step, event.case, code, total, id_number)}"


def xl_case(loan: Loan) -> str | None:
    """The Excel loan list's lost-receipt column: LR-12 · Loan found · waiting for proof"""
    if loan.lost_case is None:
        return None
    return f"{loan.lost_case_number} · {CASE_STATUS[loan.lost_case_status]}"


# ------------------------------------------------------------ Burmese words (11 Dec 2026)
# The shop's list, design/burmese_words.txt ("English : Burmese"; Teddy). Each text below is shown
# in Burmese instead of its English above, wherever it stands on its own: a tab, a title, a button,
# a chip, a filter button, a value in a table, or an item's type after its number (W-12 · ဘူး).
# Inside an English sentence, in Excel, in the change log and on Boss OK the English stays: they use
# ENGLISH (and item_label_en). Written as on the list, without its hidden characters (a zero-width
# non-joiner in "New amount (Ks)"). A list line with no Burmese stays in English. Admin → Screens →
# Words: English shows the English everywhere, from the next start (use_words, called as the app
# starts, before any window is made). tests/test_burmese.py checks this against the list.
REDEEM_WORD, RENEW_WORD, PARTIAL_WORD, ADD_MONEY_WORD = "ရွေး", "တိုးရှင်း", "ရင်းသွင်း", "ထပ်ယူ"
FORFEITED_WORD = "အပေါင်ဆုံး"
BURMESE: dict[str | tuple[str, Enum | None], str] = {
    # Tabs
    "TAB_COUNTER": "ကောင်တာ",
    # Counter
    "FIND_TITLE": "1 · ရှာပါ။",  # the list has ရှာပါ။; the step's number kept, as for steps 2 and 3
    "SEARCH": "ရှာမည်။",
    ("ITEM_TYPE_NAMES", ItemType.NORMAL): "ပုံမှန်",
    ("ITEM_TYPE_NAMES", ItemType.SMALL_BOX): "ဘူး",
    ("ITEM_TYPE_NAMES", ItemType.PACKAGE): "ထုပ်",
    "CHIP_FORFEITED": FORFEITED_WORD,
    "LOAN_FORFEITED_NO_DATE": FORFEITED_WORD,
    ("STATUS_NAMES", Status.FORFEITED): FORFEITED_WORD,  # History's Status filter and column
    "CHIP_PAST_YEAR": "ရက်လွန်နေပါသည်။",  # the list's note under Forfeited: past its 1-year date, not forfeited yet
    "CHIP_REPORTED_LOST": "စာရွက်ပျောက်({number})",
    # Redeem, Renew, Partial payment, Add money: the Counter's choice, the chips of History, Reports,
    # the Boss screen and the receipts for the boss, the Diary, and the filter buttons ("Partial" there)
    "MODE_REDEEM": REDEEM_WORD,
    ("TYPE_NAMES", TxType.REDEEM): REDEEM_WORD,
    ("EVENT_NAMES", EventKind.REDEEM): REDEEM_WORD,
    ("FILTER_LABELS", TxType.REDEEM): REDEEM_WORD,
    ("EVENT_FILTERS", EventKind.REDEEM): REDEEM_WORD,
    "MODE_RENEW": RENEW_WORD,
    ("TYPE_NAMES", TxType.RENEW): RENEW_WORD,
    ("EVENT_NAMES", EventKind.RENEW): RENEW_WORD,
    ("FILTER_LABELS", TxType.RENEW): RENEW_WORD,
    ("EVENT_FILTERS", EventKind.RENEW): RENEW_WORD,
    "MODE_PARTIAL": PARTIAL_WORD,
    ("TYPE_NAMES", TxType.PARTIAL): PARTIAL_WORD,
    ("EVENT_NAMES", EventKind.PARTIAL): PARTIAL_WORD,
    ("FILTER_LABELS", TxType.PARTIAL): PARTIAL_WORD,
    ("EVENT_FILTERS", EventKind.PARTIAL): PARTIAL_WORD,
    "MODE_ADD_MONEY": ADD_MONEY_WORD,
    ("TYPE_NAMES", TxType.ADD_MONEY): ADD_MONEY_WORD,
    ("EVENT_NAMES", EventKind.ADD_MONEY): ADD_MONEY_WORD,
    ("FILTER_LABELS", TxType.ADD_MONEY): ADD_MONEY_WORD,
    ("EVENT_FILTERS", EventKind.ADD_MONEY): ADD_MONEY_WORD,
    "TILE_GIVEN_DETAIL": ADD_MONEY_WORD + " · {n}",  # Reports' Money given out: Add money · 3
    "ROW_ADD_HOW_MUCH": "ထပ်ယူသောပမာဏ",
    "PAY_NOW": "တိုးရှင်းမည်။",
    "PAY_LATER": "အတိုးမရှင်းပါ။",
    "ROW_PAYING_OFF": "ရင်းသွင်းပမာဏ",
    "YES_COLLECTED": "ငွေသိမ်းပြီး။",
    # Lost receipts
    "CASE_SEARCH": "အမည်၊ လိပ်စာ၊",
    "TOLD_ORIGINAL_DATE": "စပေါင်သောရက်",
    "TOLD_ORIGINAL_AMOUNT": "စပေါင်သောတန်ဖိုးငွေ",
    "TOLD_RENEW_DATE": "အတိုးရှင်းသောရက်",
    "TOLD_NEW_AMOUNT": "ကျန်ရှိသောအပေါင်တန်ဖိုးငွေ",
    "VISIT_TITLE": "ပြန်လာရမည့်ရက်ချိန်း",
    "SAVE_VISIT": "သိမ်းမည်။",
    "REDEEM_NO_RECEIPT": "ရွေးမည်(စာရွက်ပျောက်)",
    "REDEEM_NOTE": "မှတ်ချက်(optional)",
    "PAYMENT_NOTE_FIELD": "မှတ်ချက်(optional)",  # the Counter's note: the same words as on the list
}

# The English of every text above that has Burmese (a dict's in full), kept as it is: Excel,
# Boss OK, the change log and English sentences use it, and Words: English brings it back.
ENGLISH = SimpleNamespace(**{
    name: dict(globals()[name]) if isinstance(globals()[name], dict) else globals()[name]
    for name in sorted({key if isinstance(key, str) else key[0] for key in BURMESE})
})
words_shown = WORDS_BURMESE


def use_words(choice: str) -> None:
    """Show the texts on the list in Burmese (WORDS_BURMESE, the default) or in English, before
    any window is made: they are read as each screen is built. A dict is changed in place, so
    every module that holds it sees the change."""
    global words_shown
    burmese = choice != WORDS_ENGLISH
    for key, text in BURMESE.items():
        if isinstance(key, tuple):
            name, member = key
            english = getattr(ENGLISH, name)
            if member not in english:  # never quietly fill a gap in a table (tests/test_choice_tables.py)
                raise KeyError(f"BURMESE has {name}[{member!r}], which the English {name} doesn't")
            globals()[name][member] = text if burmese else english[member]
        else:
            globals()[key] = text if burmese else getattr(ENGLISH, key)
    words_shown = WORDS_BURMESE if burmese else WORDS_ENGLISH


use_words(WORDS_BURMESE)
