"""
ai_reason.py — live AI reasoning over rule-uncovered elements, via the Claude Code CLI.

This automates the manual step CLAUDE.md describes: instead of a human opening
ai_prompt.txt and writing ai_findings.json by hand in a chat session, this script
does it by invoking `claude -p` headlessly with a JSON-schema-constrained prompt
built from real facts.json data, then runs the result through the same
dedupe/jargon safeguards rules.py already uses before anything reaches a report.

Usage: python3 ai_reason.py
Reads facts.json, writes ai_findings.json. Always exits 0, even on failure (writes
an empty list) — the deterministic rule-engine lane must never be blocked by an AI
call failing, timing out, or `claude` not being installed.
"""
import sys, json, subprocess, shutil
from collections import defaultdict

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, 'reconfigure'): _s.reconfigure(encoding='utf-8', errors='replace')

from rules import RULED_KINDS, dedupe_findings, check_jargon

MAX_SAMPLES_PER_KIND = 4
MAX_PROMPT_CHARS = 60000
CLAUDE_TIMEOUT_SECONDS = 150
MAX_BUDGET_USD = "1.00"

FINDING_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "level": {"type": "string", "enum": ["fail", "warn", "info"]},
                    "title": {"type": "string"},
                    "detail": {"type": "string"},
                    "element_ids": {"type": "array", "items": {"type": "integer"}}
                },
                "required": ["level", "title", "detail"]
            }
        }
    },
    "required": ["findings"]
}

def _write_empty(reason):
    json.dump([], open('ai_findings.json', 'w', encoding='utf-8'))
    print(f"ai_reason.py: {reason} — wrote empty ai_findings.json")

def build_prompt(unruled):
    """Group by kind with real ids + a few real property samples per kind, rather
    than dumping every element's full property set — keeps the prompt bounded on
    a file with thousands of unruled elements while staying grounded in real data
    (every id and sample is pulled straight from facts.json, nothing invented)."""
    by_kind = defaultdict(list)
    for e in unruled: by_kind[e['kind']].append(e)
    lines = [
        "You are an expert building-model (IFC) auditor.",
        "The deterministic rule engine has NO checks for the element kinds below.",
        "Reason from first principles: for each kind (or specific elements within it),",
        "what critical properties SHOULD exist, what is missing or wrong, and what is",
        "the real-world consequence? Group elements into one finding per real issue",
        "(e.g. 'all 40 columns of this kind have no material') rather than one finding",
        "per element — do not write more than ~15 findings total.",
        "Every element_ids value must come only from the ids listed below for that kind —",
        "never invent an id.",
        "Write every title/detail in plain English for a non-technical reader: never a",
        "raw IFC entity name (e.g. IFCROOF), a raw camelCase property name (e.g.",
        "FireRating), or raw boolean syntax (e.g. 'LoadBearing: true').",
        "Every finding's detail must start with 'AI-reasoned (no rule existed). '.",
        "Use level 'info' only for a single closing finding (no element_ids needed)",
        "explaining briefly why the rule engine found nothing on these kinds.",
        "",
    ]
    for kind, els in sorted(by_kind.items(), key=lambda kv: -len(kv[1])):
        ids = [e['id'] for e in els]
        lines.append(f"KIND: {kind}  (count: {len(els)})")
        lines.append(f"  all ids: {ids}")
        for e in els[:MAX_SAMPLES_PER_KIND]:
            lines.append(f"  sample id={e['id']} name={e['name']!r} props={e.get('props', {})}")
        lines.append("")
    text = "\n".join(lines)
    if len(text) > MAX_PROMPT_CHARS:
        text = text[:MAX_PROMPT_CHARS] + "\n...[element list truncated for length — reason about what's shown above]"
    return text

def main():
    try:
        facts = json.load(open('facts.json', encoding='utf-8'))
    except FileNotFoundError:
        _write_empty("no facts.json"); return

    unruled = [e for e in facts['elements'] if e['kind'] not in RULED_KINDS]
    if not unruled:
        _write_empty("no unruled elements — rule engine already covers this file"); return

    if not shutil.which('claude'):
        _write_empty("claude CLI not found on PATH"); return

    prompt = build_prompt(unruled)
    try:
        # Prompt goes via stdin, not argv — a large file's prompt can run past
        # Windows' command-line length limit as a literal argument.
        proc = subprocess.run(
            ['claude', '-p', '--json-schema', json.dumps(FINDING_SCHEMA),
             '--tools', '', '--max-budget-usd', MAX_BUDGET_USD],
            input=prompt, capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=CLAUDE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        _write_empty(f"claude call timed out after {CLAUDE_TIMEOUT_SECONDS}s"); return

    if proc.returncode != 0:
        _write_empty(f"claude call failed: {(proc.stderr or proc.stdout).strip()[:300]}"); return

    try:
        findings = json.loads(proc.stdout)['findings']
    except (json.JSONDecodeError, KeyError, TypeError):
        _write_empty("could not parse claude output as the expected JSON shape"); return

    # Trust nothing blindly: strip any id the model wrote that isn't a real element
    # in this file — "never invent an id" is enforced here, not just requested in the prompt.
    valid_ids = {e['id'] for e in facts['elements']}
    for f in findings:
        f['source'] = 'ai'
        if 'element_ids' in f:
            f['element_ids'] = [i for i in f['element_ids'] if i in valid_ids]
            if not f['element_ids']: del f['element_ids']

    findings = dedupe_findings(findings)
    check_jargon(findings, 'ai_findings.json (live)')
    json.dump(findings, open('ai_findings.json', 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
    print(f"ai_reason.py: wrote {len(findings)} live AI finding(s) to ai_findings.json")

if __name__ == '__main__':
    main()
