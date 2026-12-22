"""Exact, bounded CAD topic lookup using only the Python standard library."""

import argparse
import ast
import json
from pathlib import Path
import sys


SKILL_ROOT = Path(__file__).resolve().parents[1]
MAX_LINES = 120
MAX_CHARACTERS = 5000


def section(path, heading):
    lines = path.read_text(encoding="utf-8").splitlines()
    matches = [i for i, line in enumerate(lines) if line == heading]
    if len(matches) != 1:
        raise ValueError(f"Expected one exact heading {heading!r} in {path.name}")
    start = matches[0]
    level = len(heading) - len(heading.lstrip("#"))
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].startswith("#") and
                len(lines[i]) - len(lines[i].lstrip("#")) <= level), len(lines))
    return "\n".join(lines[start:end]).rstrip() + "\n"


def signature(root, filename, symbol):
    path = root / "scripts" / "foundation" / "cadkit" / filename
    node = ast.parse(path.read_text(encoding="utf-8"))
    for name in symbol.split("."):
        matches = [item for item in node.body
                   if isinstance(item, (ast.ClassDef, ast.FunctionDef)) and item.name == name]
        if len(matches) != 1:
            raise ValueError(f"Missing canonical symbol: {filename}:{symbol}")
        node = matches[0]
    if not isinstance(node, ast.FunctionDef):
        raise ValueError(f"Not a callable definition: {symbol}")
    return f"{symbol}({ast.unparse(node.args)})"


def bounded(text):
    if len(text) > MAX_CHARACTERS or len(text.splitlines()) > MAX_LINES:
        raise ValueError("Lookup exceeds 120 lines / 5000 characters; narrow the topic. No output emitted.")
    return text


def contract_pages(text):
    pages, current = [], ""
    for line in text.splitlines(keepends=True):
        if len(line) > 4400:
            raise ValueError("Contract line exceeds page capacity; no contract text emitted.")
        if current and (len(current) + len(line) > 4400 or len(current.splitlines()) >= 100):
            pages.append(current)
            current = ""
        current += line
    if current:
        pages.append(current)
    return pages


def initial_discovery(root):
    resources = [root / "scripts" / "drilled_plate.py"] + [
        root / "recipes" / "drilled-plate" / name
        for name in ("README.md", "PROJECT_README.md", "input.schema.json",
                     "model.py", "checks.py", "plate_spec.py")
    ]
    if not any(path.exists() or path.is_symlink() for path in resources):
        return "\nNo bundled geometry recipe is available here; use the generic path above.\n"
    missing = [path.relative_to(root).as_posix() for path in resources if not path.is_file()]
    if missing:
        raise FileNotFoundError("Incomplete installed geometry recipe: " + ", ".join(missing))
    recipe = resources[1].read_text(encoding="utf-8").replace(
        "](input.schema.json)", "](recipes/drilled-plate/input.schema.json)")
    return ("\n## Available opt-in geometry recipe (source generation only)\n"
            "Source: recipes/drilled-plate/README.md (paths relative to installed skill)\n\n" +
            recipe.rstrip() + "\n")


def lookup(topic=None, *, contract=False, page=1, root=SKILL_ROOT):
    references = root / "references"
    index = json.loads((references / "lookup-index.json").read_text(encoding="utf-8"))
    if topic is None:
        return bounded("# Exact lookup topics\n\n" + "\n".join(
            f"- {name}: {entry['title']}" for name, entry in index.items()) +
            "\n\nUse: python \"<skill>\\scripts\\lookup.py\" TOPIC\n"
            "Complete contract: TOPIC --contract [--page N]; every page is bounded.\n"
            "No CAD imports, environment setup, hidden paths or global searches.\n")
    if topic not in index:
        raise ValueError("Unknown exact topic. Run lookup.py --list for supported keys.")
    entry = index[topic]
    document = references / entry["contract_file"]
    contract_text = section(document, entry["contract_heading"])
    if contract:
        pages = contract_pages(contract_text)
        if not 1 <= page <= len(pages):
            raise ValueError(f"Contract page must be in 1..{len(pages)}")
        continuation = (f"Next: {topic} --contract --page {page + 1}"
                        if page < len(pages) else "End of complete section; follow its canonical links as needed.")
        return bounded(f"# {topic}: complete contract {page}/{len(pages)}\n"
                       f"Source: references/{entry['contract_file']} | {entry['contract_heading']}\n\n"
                       + pages[page - 1] + f"\n{continuation}\n")
    card = section(references / "lookup-cards.md", "## " + entry["title"])
    signatures = "\n".join(signature(root, filename, symbol)
                           for filename, symbol in entry.get("symbols", []))
    text = card
    if topic == "initial-model":
        text += initial_discovery(root)
    if signatures:
        text += "\nCanonical signatures (AST, no imports; methods include self):\n```python\n"
        text += signatures + "\n```\n"
    text += (f"\nComplete contract: {topic} --contract --page 1\n"
             f"Source: references/{entry['contract_file']} | {entry['contract_heading']}\n"
             "Cards are entry points, not waivers of safety, approval or required checks.\n")
    return bounded(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topic", nargs="?", help="Exact key from --list; no fuzzy/path lookup")
    parser.add_argument("--list", action="store_true", help="List supported exact topic keys")
    parser.add_argument("--contract", action="store_true", help="Read the complete canonical section by page")
    parser.add_argument("--page", type=int, default=None, help="Positive contract page, starting at 1")
    args = parser.parse_args()
    if args.list and args.topic:
        parser.error("--list does not accept a topic")
    if (args.contract and not args.topic) or (args.page is not None and not args.contract):
        parser.error("--contract requires a topic; --page requires --contract")
    try:
        text = lookup(args.topic, contract=args.contract, page=args.page if args.page is not None else 1)
    except (OSError, ValueError, SyntaxError, KeyError) as error:
        parser.error(str(error))
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    main()
