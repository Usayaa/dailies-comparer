"""Connections: Sports Edition (NYT / The Athletic)
https://www.nytimes.com/athletic/connections-sports-edition/

Example share text:

    Connections: Sports Edition #806
    Average mistakes today: 1.8
    🟢🟢🟢🟢
    🟡🟡🟡🟡
    🟣🔵🔵🔵
    🔵🔵🔵🔵
    🟣🟣🟣🟣
    Play the puzzle: https://www.nytimes.com/athletic/connections-sports-edition/?share=true

The same game as Connections, but with circles instead of squares and a
different first line, so this class reuses connections.py and only swaps the
patterns. The "average mistakes today" of all players is stored too.
"""

import re

from .connections import Connections

HEADER = re.compile(r"Connections:\s*Sports Edition\s*#\s*([\d.,]+)", re.IGNORECASE)
ROW = re.compile(r"[🟡🟢🔵🟣]{4}")
COLOR_NAMES = {"🟡": "yellow", "🟢": "green", "🔵": "blue", "🟣": "purple"}
AVERAGE = re.compile(r"Average mistakes today:\s*([\d.,]+)", re.IGNORECASE)


class ConnectionsSports(Connections):
    slug = "connections-sports"
    name = "Connections Sports"
    url = "https://www.nytimes.com/athletic/connections-sports-edition/"
    header = HEADER
    row = ROW
    color_names = COLOR_NAMES

    def parse(self, text):
        parsed = super().parse(text)
        if parsed is not None:
            average = AVERAGE.search(text)
            if average:
                parsed.details["average_mistakes"] = float(average.group(1).replace(",", "."))
        return parsed
