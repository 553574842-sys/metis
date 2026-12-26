"""Vendored frontmatter_field_checks from tripleyak/SkillForge 4fc8bb48, scripts/validate_skill.py.
Restricted here to the two fields Metis emits.

MIT License

Copyright (c) 2025

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

"""
import re
from typing import Any, Dict, List, Tuple

REQUIRED_PROPERTIES = ALLOWED_PROPERTIES = {"name", "description"}
NAME_MAX_LENGTH = 64
DESCRIPTION_MAX_LENGTH = 1024
PINNED_MODEL_REGEX = r'claude-.*-\d{8}'
NAME_REGEX = r'^[a-z][a-z0-9-]*[a-z0-9]$|^[a-z]$'  # Single char or multi-char ending in alnum


def frontmatter_field_checks(frontmatter: Dict[str, Any]) -> List[Tuple[str, bool, str, str]]:
    """Run the core frontmatter field checks shared by both validators.

    Returns a list of (check_name, passed, message, severity) records where
    severity is "error" or "warning".
    """
    records: List[Tuple[str, bool, str, str]] = []

    def check(name: str, passed: bool, message: str, severity: str = "error") -> None:
        records.append((name, bool(passed), message, severity))

    # Required fields
    for field in sorted(REQUIRED_PROPERTIES):
        check(
            f"frontmatter.{field}",
            field in frontmatter and bool(frontmatter[field]),
            f"Missing required frontmatter field: {field}",
        )

    # Unexpected properties
    unexpected_keys = set(frontmatter.keys()) - ALLOWED_PROPERTIES
    check(
        "frontmatter.allowed_properties",
        not unexpected_keys,
        f"Unexpected frontmatter properties: {', '.join(sorted(unexpected_keys))}. "
        f"Allowed: {', '.join(sorted(ALLOWED_PROPERTIES))}",
    )

    # Name format and length
    if "name" in frontmatter:
        name = str(frontmatter["name"]).strip()
        check(
            "frontmatter.name.format",
            bool(re.match(NAME_REGEX, name)) and "--" not in name,
            f"Skill name should be hyphen-case (start with letter, no consecutive hyphens): {name}",
        )
        check(
            "frontmatter.name.length",
            len(name) <= NAME_MAX_LENGTH,
            f"Skill name too long ({len(name)} chars, max {NAME_MAX_LENGTH} "
            "per agentskills.io portability rules)",
        )

    # Description shape and length
    if "description" in frontmatter:
        desc = str(frontmatter["description"])
        check(
            "frontmatter.description.characters",
            "<" not in desc and ">" not in desc,
            "Description cannot contain angle brackets (< or >) "
            "(agentskills.io portability rule)",
        )
        check(
            "frontmatter.description.length",
            len(desc) <= DESCRIPTION_MAX_LENGTH,
            f"Description too long ({len(desc)} chars, max {DESCRIPTION_MAX_LENGTH} "
            "per agentskills.io portability rules)",
        )

    # user-invocable must be a real boolean
    if "user-invocable" in frontmatter:
        value = frontmatter["user-invocable"]
        check(
            "frontmatter.user-invocable.type",
            isinstance(value, bool),
            f"user-invocable must be a boolean (got {type(value).__name__})",
        )

    # model must not be pinned to a dated model ID
    if "model" in frontmatter:
        model = str(frontmatter["model"])
        check(
            "frontmatter.model.pinned",
            re.search(PINNED_MODEL_REGEX, model) is None,
            f"model: pinned to a dated model ID ({model}) - pin a family alias or omit",
        )

    return records
