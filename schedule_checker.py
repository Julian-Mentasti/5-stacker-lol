"""
Schedule Checker for League of Legends 5-Stack Sessions.
Determines whether a proposed session falls inside the official Ranked 5s queue window,
or whether it automatically falls back to Ranked Flex (5-player premade).
Supports natural language time parsing via dateparser.
"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import List, Optional, Tuple
import pytz

try:
    import dateparser
    HAS_DATEPARSER = True
except ImportError:
    dateparser = None
    HAS_DATEPARSER = False


def _fallback_parse_time(time_str: str, tz: pytz.BaseTzInfo, default_hour: int = 20) -> Optional[datetime]:
    """Built-in regex fallback parser when dateparser is not installed."""
    now = datetime.now(tz)
    s = time_str.strip().lower()
    base_date = now.date()

    weekday_map = {
        "mon": 0, "monday": 0,
        "tue": 1, "tues": 1, "tuesday": 1,
        "wed": 2, "wednesday": 2,
        "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
        "fri": 4, "friday": 4,
        "sat": 5, "saturday": 5,
        "sun": 6, "sunday": 6,
    }

    found_day = False
    if "tomorrow" in s:
        base_date = base_date + timedelta(days=1)
        found_day = True
    elif "today" in s or "tonight" in s:
        found_day = True
    else:
        for w_name, w_idx in weekday_map.items():
            if re.search(r'\b' + w_name + r'\b', s):
                days_ahead = (w_idx - now.weekday()) % 7
                if days_ahead == 0 and ("next" in s or (now.hour >= default_hour and "today" not in s)):
                    days_ahead = 7
                base_date = base_date + timedelta(days=days_ahead)
                found_day = True
                break

    time_match = re.search(r'(\d{1,2})(?::(\d{2}))?\s*(am|pm)?', s)
    hour = default_hour
    minute = 0
    if time_match:
        raw_h = int(time_match.group(1))
        raw_m = int(time_match.group(2)) if time_match.group(2) else 0
        meridiem = time_match.group(3)
        if meridiem:
            if meridiem == "pm" and raw_h < 12:
                hour = raw_h + 12
            elif meridiem == "am" and raw_h == 12:
                hour = 0
            else:
                hour = raw_h
        else:
            if raw_h <= 12 and ("tonight" in s or "night" in s or "pm" in s or raw_h in [7, 8, 9, 10, 11]):
                hour = raw_h + (12 if raw_h < 12 else 0)
            else:
                hour = raw_h
        minute = raw_m

    try:
        combined = datetime.combine(base_date, time(hour, minute))
        aware = tz.localize(combined)
        if aware < now and (now - aware).total_seconds() > 1800:
            if not found_day:
                aware = aware + timedelta(days=1)
            else:
                aware = aware + timedelta(days=7)
        return aware
    except Exception:
        return None


DAY_SHORT_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _format_hour_12h(hour: int) -> str:
    h = hour % 24
    suffix = "AM" if h < 12 else "PM"
    disp = h % 12 or 12
    return f"{disp}{suffix}"


def _format_days_label(days: List[int]) -> str:
    ordered = sorted({d for d in days if 0 <= d <= 6})
    if not ordered:
        return "None"
    if len(ordered) == 7:
        return "Daily"
    if ordered == list(range(ordered[0], ordered[-1] + 1)) and len(ordered) >= 3:
        return f"{DAY_SHORT_NAMES[ordered[0]]}–{DAY_SHORT_NAMES[ordered[-1]]}"
    return ", ".join(DAY_SHORT_NAMES[d] for d in ordered)


class RankedSchedule:
    def __init__(
        self,
        timezone_str: str = "America/New_York",
        start_hour: int = 20,
        end_hour: int = 1,
        active_days: Optional[List[int]] = None,
        ranked_5s_enabled: bool = True,
    ):
        self.timezone_str = timezone_str
        self.tz = pytz.timezone(timezone_str)
        # Default Riot 2026 Ranked 5s windows: Friday, Saturday, Sunday 20:00 - 01:00 (next day)
        # Weekdays: 0=Monday .. 4=Friday, 5=Saturday, 6=Sunday
        self.active_days = sorted({d for d in (active_days if active_days is not None else [4, 5, 6]) if 0 <= d <= 6})
        self.window_start_hour = start_hour % 24  # default 8:00 PM
        self.window_end_hour = end_hour % 24      # default 1:00 AM next day
        self.ranked_5s_enabled = ranked_5s_enabled

    def format_schedule_summary(self) -> str:
        """Human-readable summary of the active Ranked 5s schedule window."""
        if not self.ranked_5s_enabled or not self.active_days:
            return "Ranked Flex & 5-Stack queues are available 24/7"
        days_str = _format_days_label(self.active_days)
        start_str = _format_hour_12h(self.window_start_hour)
        end_str = _format_hour_12h(self.window_end_hour)
        return f"Ranked 5s runs {days_str} {start_str}–{end_str}. Ranked Flex is 24/7"

    def parse_target_time(self, time_str: str) -> Tuple[datetime, str, bool]:
        """
        Parses a natural language time string into an aware datetime and formatted display string.
        Returns: (target_dt, display_str, is_parsed_successfully)
        """
        if not time_str or not time_str.strip():
            now = datetime.now(self.tz)
            return now, now.strftime("%A %b %d at %I:%M %p %Z"), False

        normalized = time_str.strip()
        parsed = None

        if HAS_DATEPARSER and dateparser:
            # Handle 'tonight' edge-cases
            norm_dateparser = normalized
            if "tonight" in norm_dateparser.lower():
                sub = norm_dateparser.lower().replace("tonight", "").strip()
                if not sub:
                    norm_dateparser = f"today {self.window_start_hour}:00"
                else:
                    norm_dateparser = f"today {sub}"

            try:
                parsed = dateparser.parse(
                    norm_dateparser,
                    settings={
                        "TIMEZONE": self.timezone_str,
                        "TO_TIMEZONE": self.timezone_str,
                        "RETURN_AS_TIMEZONE_AWARE": True,
                        "PREFER_DATES_FROM": "future",
                    }
                )
            except Exception:
                parsed = None

        if not parsed:
            parsed = _fallback_parse_time(time_str, self.tz, self.window_start_hour)

        now = datetime.now(self.tz)
        if parsed:
            if parsed < now and (now - parsed).total_seconds() > 1800:
                parsed = parsed + timedelta(days=1)
            display = parsed.strftime("%A %b %d at %I:%M %p %Z")
            return parsed, display, True
        else:
            return now, time_str.strip(), False

    def evaluate_time(self, dt: Optional[datetime] = None) -> dict:
        """
        Evaluate if a given datetime is within the Ranked 5s active window.
        Returns a dictionary with status, recommended mode, reason, target ISO, and next window.
        """
        if dt is None:
            dt = datetime.now(self.tz)
        elif dt.tzinfo is None:
            dt = self.tz.localize(dt)
        else:
            dt = dt.astimezone(self.tz)

        if not self.ranked_5s_enabled or not self.active_days:
            return {
                "is_ranked_5s": False,
                "mode": "Ranked Flex / Squad Queue",
                "status": "FLEX_ONLY",
                "description": "✅ Ranked Flex & 5-Stack queues are available 24/7 (Ranked 5s window check disabled).",
                "evaluated_time": dt.strftime("%Y-%m-%d %I:%M %p %Z"),
                "target_iso": dt.isoformat(),
                "target_timestamp": int(dt.timestamp()),
                "next_window_start": "N/A",
                "next_window_iso": None,
                "next_window_timestamp": None,
            }

        weekday = dt.weekday()
        current_time = dt.time()
        overflow_days = {(d + 1) % 7 for d in self.active_days}

        is_ranked_5s = False

        if self.window_start_hour > self.window_end_hour:
            # Overnight window (e.g. 20:00 - 01:00 next day)
            if weekday in self.active_days and current_time >= time(self.window_start_hour, 0):
                is_ranked_5s = True
            elif weekday in overflow_days and current_time < time(self.window_end_hour, 0):
                is_ranked_5s = True
        elif self.window_start_hour < self.window_end_hour:
            # Same-day window (e.g. 14:00 - 22:00)
            if weekday in self.active_days and time(self.window_start_hour, 0) <= current_time < time(self.window_end_hour, 0):
                is_ranked_5s = True
        else:
            # 24-hour window on active days
            is_ranked_5s = weekday in self.active_days

        if is_ranked_5s:
            mode = "Ranked 5s (Weekend Queue)"
            status = "OPEN"
            desc = "✅ Ranked 5s window is ACTIVE! Tournament draft enabled."
        else:
            mode = "Ranked Flex (Fallback)"
            status = "FALLBACK"
            desc = "⚠️ Ranked 5s window closed. Falling back to 5-Stack Ranked Flex (24/7 Queue)."

        next_window = self.get_next_window(dt)

        return {
            "is_ranked_5s": is_ranked_5s,
            "mode": mode,
            "status": status,
            "description": desc,
            "evaluated_time": dt.strftime("%Y-%m-%d %I:%M %p %Z"),
            "target_iso": dt.isoformat(),
            "target_timestamp": int(dt.timestamp()),
            "next_window_start": next_window.strftime("%A %b %d at %I:%M %p %Z") if next_window else "N/A",
            "next_window_iso": next_window.isoformat() if next_window else None,
            "next_window_timestamp": int(next_window.timestamp()) if next_window else None,
        }

    def get_next_window(self, dt: Optional[datetime] = None) -> Optional[datetime]:
        """Find the start of the next Ranked 5s window from dt."""
        if dt is None:
            dt = datetime.now(self.tz)
        elif dt.tzinfo is None:
            dt = self.tz.localize(dt)
        else:
            dt = dt.astimezone(self.tz)

        if not self.ranked_5s_enabled or not self.active_days:
            return None

        # Check the next 7 days for the next configured active day at window_start_hour
        for day_offset in range(8):
            candidate_date = (dt + timedelta(days=day_offset)).date()
            candidate_dt = self.tz.localize(datetime.combine(candidate_date, time(self.window_start_hour, 0)))
            if candidate_dt.weekday() in self.active_days and candidate_dt > dt:
                return candidate_dt
        return None
