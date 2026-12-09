"""Snapshot the signed-out ShootyHoops rankings table for the private Hub.

Requires Playwright and its Chromium runtime. Run before export_hub.py.
"""
import datetime as dt
import json
from pathlib import Path
import re
import tempfile

URL = "https://shootyhoops.net/rankings"
OUTPUT = Path(__file__).resolve().parents[1] / "data/raw/shootyhoops/rankings.json"
COLUMNS = ("KenPom", "AdjEM", "Torvik", "EvanMiya")


def parse_table(headers, rows):
    positions = {label: headers.index(label) for label in COLUMNS}
    widest = max(positions.values())
    result = {}
    for row in rows:
        if len(row["cells"]) <= widest:
            raise ValueError("Ranking row is missing columns")
        name = re.split(r"\s*[▲▼]\s*\d+\s*$", row["team"].splitlines()[0])[0].strip()
        if not name or name in result:
            raise ValueError(f"Missing or duplicate team name: {name!r}")
        values = {}
        for label, col in positions.items():
            text = row["cells"][col].replace("−", "-").strip()
            if text in {"", "-", "–", "—"}:
                values[label] = None
            elif label == "AdjEM":
                values[label] = float(text)
            else:
                rank = int(text)
                if not 1 <= rank <= 400:
                    raise ValueError(f"Invalid {label} rank for {name}: {rank}")
                values[label] = rank
        result[name] = values
    if len(result) < 350 or any(sum(row[label] is not None for row in result.values()) < 350 for label in ("KenPom", "Torvik", "EvanMiya")):
        raise ValueError(f"Incomplete national rankings table ({len(result)} teams)")
    return result


def fetch_table():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            response = page.goto(URL, wait_until="domcontentloaded")
            if response is None or not response.ok:
                raise RuntimeError(f"Rankings page unavailable (HTTP {response.status if response else 'unknown'})")
            table = page.get_by_role("table").filter(has=page.get_by_role("button", name="KenPom", exact=True))
            table.get_by_role("row").nth(350).wait_for(timeout=15000)
            return table.evaluate("""table => {
              const [head, ...body] = [...table.rows];
              const headers = [...head.cells].map(cell => cell.querySelector("button")?.innerText.trim() ?? cell.innerText.trim());
              const teamColumn = headers.indexOf("Team");
              return {
                headers,
                rows: body.map(row => ({
                  team: row.cells[teamColumn]?.querySelector("a")?.innerText.trim() || "",
                  cells: [...row.cells].map(cell => cell.innerText.trim())
                }))
              };
            }""")
        finally:
            browser.close()


def main():
    table = fetch_table()
    teams = parse_table(table["headers"], table["rows"])
    captured = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=OUTPUT.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump({"captured_utc": captured, "source_url": URL, "teams": teams}, stream)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    temporary.replace(OUTPUT)
    print(f"Saved {len(teams)} ranking rows to {OUTPUT}")


if __name__ == "__main__":
    main()
