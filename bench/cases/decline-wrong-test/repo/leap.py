def is_leap(year: int) -> bool:
    """Gregorian rule: every 4th year, except centuries that are not divisible by 400."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
