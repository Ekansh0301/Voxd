"""Keep personal details out of text TARS sends off the laptop (web AIs, later cloud
models): swap them for placeholders, and swap the placeholders back in the answer."""

import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\w)(?:\+\d{1,3}[\s-]?)?(?:\d[\s-]?){9,12}\d(?!\w)")
LONG_NUMBER = re.compile(r"(?<!\w)\d{7,}(?!\w)")


CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")  # 13 to 19 digits, spaced or dashed


def redact(text: str, profile: dict[str, str] | None = None) -> tuple[str, dict[str, str]]:
    """'Mail ravi@x.in about roll 2021101' -> ('Mail [EMAIL1] about roll [NUMBER1]', mapping)."""
    mapping: dict[str, str] = {}
    out = text

    def tag_for(label: str, found: str) -> str:
        n = 1
        while (
            f"[{label}{n}]" in text or f"[{label}{n}]" in mapping
        ):  # never reuse a tag the text has
            n += 1
        tag = f"[{label}{n}]"
        mapping[tag] = found
        return tag

    for key, value in sorted((profile or {}).items(), key=lambda kv: -len(kv[1])):
        if len(value.strip()) < 3:
            continue
        # a name matches however it is spaced ("Ravi  Kumar", a non-breaking space), as a whole word
        word = r"(?<!\w)" + r"\s+".join(re.escape(w) for w in value.split()) + r"(?!\w)"
        if re.search(word, out, re.I):
            tag = f"[{key.upper()}]"
            mapping[tag] = value
            out = re.sub(word, tag.replace("\\", "\\\\"), out, flags=re.I)
    for pattern, label in (
        (EMAIL, "EMAIL"),
        (CARD, "CARD"),
        (PHONE, "PHONE"),
        (LONG_NUMBER, "NUMBER"),
    ):
        seen: dict[str, str] = {}

        def swap(m: re.Match, label=label, seen=seen) -> str:
            found = m.group(0)
            if found not in seen:
                seen[found] = tag_for(label, found)
            return str(seen[found])

        out = pattern.sub(swap, out)
    return out, mapping


def restore(text: str, mapping: dict[str, str]) -> str:
    for tag, value in mapping.items():
        text = text.replace(tag, value)
    return text
