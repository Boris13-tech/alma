from app.core.dates import parse_french_datetime

for text in [
    "aujourd'hui a 23h",
    "aujourd hui a 23h",
    "aujourd'hui a 22h",
    "aujourd hui a 22h",
]:
    result = parse_french_datetime(text, "Europe/Bucharest")
    print(repr(text), "=>", repr(result))
