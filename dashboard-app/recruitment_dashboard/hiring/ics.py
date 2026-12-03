"""Calendar invitation files (.ics, RFC 5545). Pure Python, no Frappe import.

One file per recipient, listing only that recipient as attendee, so no email
reveals anyone else's address. The same UID is used for an interview's
invitation, changes and cancellation, with SEQUENCE going up each time, so
calendar programs update or remove the one entry instead of adding another.

Times are written in UTC ("Z"), which every calendar program reads correctly
and shows in the reader's own time zone (India has no daylight saving, so the
interview time never shifts).
"""

from datetime import timezone

PRODID = "-//Sequoia HR//Interviews//EN"


def escape(text):
    """TEXT value escaping (RFC 5545 3.3.11)."""
    text = str(text or "")
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return text.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def fold(line):
    """Fold a content line at 75 octets (RFC 5545 3.1), never inside a UTF-8 character."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts, start, limit = [], 0, 75
    while start < len(raw):
        end = min(start + limit, len(raw))
        while end < len(raw) and (raw[end] & 0xC0) == 0x80:  # continuation byte
            end -= 1
        parts.append(raw[start:end].decode("utf-8"))
        start, limit = end, 74  # following lines start with one space
    return "\r\n ".join(parts)


def utc(dt):
    """Aware datetime -> 20261204T053000Z."""
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def build(*, uid, sequence, method, start, end, stamp, summary, description, location,
          organizer, attendee):
    """The whole .ics text. `method` is REQUEST (new or changed) or CANCEL.
    start/end/stamp are timezone-aware datetimes."""
    if method not in ("REQUEST", "CANCEL"):
        raise ValueError("method must be REQUEST or CANCEL")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:{escape(uid)}",
        f"SEQUENCE:{int(sequence)}",
        f"DTSTAMP:{utc(stamp)}",
        f"DTSTART:{utc(start)}",
        f"DTEND:{utc(end)}",
        f"SUMMARY:{escape(summary)}",
        f"DESCRIPTION:{escape(description)}",
        f"LOCATION:{escape(location)}",
        f"ORGANIZER:mailto:{organizer}",
        f"ATTENDEE;ROLE=REQ-PARTICIPANT;RSVP=FALSE:mailto:{attendee}",
        "STATUS:" + ("CANCELLED" if method == "CANCEL" else "CONFIRMED"),
        "TRANSP:OPAQUE",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(fold(line) for line in lines) + "\r\n"
