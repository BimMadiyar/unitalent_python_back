from bs4 import BeautifulSoup
import json
import re

html = """PUT_YOUR_TABLE_HTML_HERE"""

soup = BeautifulSoup(html, "html.parser")

table = soup.find("table", class_="clTbl")
rows = table.find_all("tr")

# --- 1) Extract day names ---
header_tds = rows[0].find_all("td")[1:]
days = []

for td in header_tds:
    span = td.find("span")
    if span and span.has_attr("title"):
        days.append(span["title"])
    else:
        days.append(td.get_text(strip=True))

schedule = {day: [] for day in days}

# --- 2) Parse each schedule row ---
for row in rows[1:]:
    tds = row.find_all("td")
    if not tds:
        continue

    # Time range
    time_spans = tds[0].find_all("span")
    if len(time_spans) < 2:
        continue

    start_time = time_spans[0].get_text(strip=True)
    end_time = time_spans[1].get_text(strip=True)
    time_range = f"{start_time}-{end_time}"

    # For each day column
    for day_idx, cell in enumerate(tds[1:]):
        a = cell.find("a")
        if not a:
            continue

        course_code = a.get_text(strip=True)

        # course title
        details_span = cell.find("span", attrs={"name": "details"})
        course_title = details_span.get_text(" ", strip=True) if details_span else ""

        # detect Lecture / Practice from <span title="">
        type_span = cell.find("span", title=re.compile(r"(Theory|Practice)"))
        lesson_type = ""

        if type_span:
            t = type_span["title"]
            if t == "Theory":
                lesson_type = "Lecture"
            elif t == "Practice":
                lesson_type = "Practice"

        # detect room to check VR / Online
        room = ""
        for span in cell.find_all("span"):
            if span.get("name") == "details":
                continue
            text = span.get_text(strip=True)
            # room format examples: D214, G102, VR 21
            if re.match(r"[A-Z]{1,3}\s?\d{1,3}", text):
                room = text

        # If room starts with VR → online
        if room.startswith("VR"):
            lesson_type = "Online"

        # add to schedule
        schedule[days[day_idx]].append({
            "time": time_range,
            "course_code": course_code,
            "course_title": course_title,
            "type": lesson_type
        })

# --- 3) Output ---
print(json.dumps(schedule, indent=2, ensure_ascii=False))
