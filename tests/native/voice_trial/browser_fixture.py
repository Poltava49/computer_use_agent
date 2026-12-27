# Copyright 2026 Computer Use Agent contributors
"""Generate a local, synthetic Safari disclosure fixture after the build."""

import argparse
from html import escape
from pathlib import Path

PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; script-src 'unsafe-inline'; form-action 'none'">
<title>Проверка раскрытия</title>
</head>
<body>
<h1>Раскройте один раздел</h1>
"""
END = """<script>
for (const button of document.querySelectorAll("button")) {
    const panel = document.getElementById(button.getAttribute("aria-controls"));
    button.addEventListener("click", () => {
        const expanded = button.getAttribute("aria-expanded") === "true";
        button.setAttribute("aria-expanded", String(!expanded));
        panel.hidden = expanded;
    });
}
</script>
</body>
</html>
"""


def render(first: str, second: str, *, reverse: bool) -> str:
    names = (first.strip(), second.strip())
    if not all(names) or names[0].casefold() == names[1].casefold():
        msg = "Use two distinct non-empty synthetic labels."
        raise ValueError(msg)
    sections = [
        f'<button type="button" aria-expanded="false" aria-controls="p{i}">'
        f"{escape(name)}</button>\n"
        f'<p id="p{i}" hidden>Раздел {i} раскрыт.</p>\n'
        for i, name in enumerate(names, 1)
    ]
    if reverse:
        sections.reverse()
    return PAGE + "".join(sections) + END


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", required=True)
    parser.add_argument("--second", required=True)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        page = render(args.first, args.second, reverse=args.reverse)
        with args.output.open("x", encoding="utf-8") as target:
            target.write(page)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
