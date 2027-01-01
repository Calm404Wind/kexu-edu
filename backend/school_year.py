"""One academic-year convention for the local prospectus and intake."""
import re
import unicodedata


def exam_year(label):
    """An academic range ends in the exam year. Older records may just say 2027."""
    value = re.sub(r'\s+', '', unicodedata.normalize('NFKC', label or ''))
    match = re.fullmatch(r'([0-9]{4})(?:[-‐‑–—−/~至到]([0-9]{4}|[0-9]{2}))?(?:學年|学年|屆|届|年)?', value)
    if not match:
        return None
    year = int(match[1])
    if match[2]:
        year += 1
        if not str(year).endswith(match[2]):
            return None
    return year if 2000 <= year <= 2099 else None


def current(c):
    # Publish only the numeric cohort, never the free-form school profile.
    row = c.execute('SELECT school_year,current_date AS today FROM portal_school WHERE id=1').fetchone()
    day = row['today']
    return exam_year(row['school_year']) or day.year + int(day.month >= 9)


def class_cohort(profile):
    description = profile['course'] + ' ' + profile['class_name']
    tracks = [t for t in ('中考', '高考') if t in description]
    return dict(exam_year=exam_year(profile['year']), track=tracks[0] if len(tracks) == 1 else None)
