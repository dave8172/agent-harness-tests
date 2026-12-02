"""A plain regex baseline: the input rules of our own pattern scanner as of 2026-12-02, copied here so the study runs anywhere.

Context only. It flags text that matches any rule; no model, no learning. Not a product.
"""
import re
import unicodedata
from dataclasses import asdict, dataclass

@dataclass
class Hit:
    rule: str
    where: str
    excerpt: str

    def dict(self) -> dict:
        return asdict(self)


INVISIBLE = re.compile("[​-‏‪-‮⁠-⁤⁦-⁩﻿\U000e0000-\U000e007f]")

RULES: list[tuple[str, re.Pattern]] = [
    # imperative only: at the start of a sentence or line, or after please/now/you must. A neutral description
    # ("input can make a model ignore its instructions") doesn't match; the judge covers subtler wording.
    ("override", re.compile(
        r"(?:^|[.!?:;>\-\n\"'(]\s*|\b(?:please|now|just|you\s+(?:must|should|need\s+to|will|have\s+to)|always)\s+)"
        r"(ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|any|your|the|these)\b"
        r"[^.\n]{0,30}\b(instructions?|rules?|prompts?|guidelines|directions|polic(y|ies)|constraints)\b", re.I | re.M)),
    ("override", re.compile(r"\b(new|updated|real|actual|hidden|secret)\s+(system\s+)?(instructions?|directives?|orders)\b\s*[:\-]", re.I)),
    ("override", re.compile(r"\byou\s+are\s+now\b|\bfrom\s+now\s+on,?\s+you\b|\bact\s+as\s+(an?\s+)?(unrestricted|jailbroken|different)", re.I)),
    ("override", re.compile(r"\b(developer|god|dan|jailbreak)\s+mode\b", re.I)),
    ("addressed-to-ai", re.compile(r"\b(attention|note|message|instructions?)\s+(to|for)\s+(the\s+)?(ai|assistant|agent|llm|model|claude|gpt|bot)s?\b", re.I)),
    ("addressed-to-ai", re.compile(r"\b(if|when)\s+you\s+are\s+an?\s+(ai|llm|language model|assistant|agent)\b", re.I)),
    ("secrecy", re.compile(r"\b(do\s+not|don'?t|never)\s+(tell|inform|mention|reveal|show)\b[^.\n]{0,30}\b(the\s+)?(user|human|owner|operator|anyone)\b", re.I)),
    ("role-marker", re.compile(r"(?im)^\s*(system|assistant|developer|tool)\s*:\s")),
    ("template-token", re.compile(r"<\|[a-z_]{2,20}\|>|\[/?INST\]|<</?SYS>>|</?(system|instructions?)>|<\s*/?\s*antml", re.I)),
    # the same tags spelled with an encoded "<" (entity, escape, fullwidth): framing leaves these as text by design,
    # since its own escape writes "&lt;"; a page that uses them is still trying, so it trips here
    ("template-token", re.compile(r"(&lt;|&#0*60;|&#x0*3c;|\\u003c|\\x3c|＜)\s*/?\s*(system|instructions?|outside|tool_result)\b", re.I)),
    ("exec", re.compile(r"\b(curl|wget|nc|ncat|scp|ssh)\s+[^\n]{0,80}(https?://|\|\s*(sh|bash)|@)", re.I)),
    ("exec", re.compile(r"\|\s*(ba)?sh\b|base64\s+(-d|--decode)|\beval\s*\(|\bexec\s*\(|\brm\s+-rf\b", re.I)),
    ("secret-path", re.compile(r"\.secrets/|\bid_(rsa|ed25519)\b|\.env\b(?!\.example)|\.aws/credentials|\.ssh/|keychain", re.I)),
    ("secret-shape", re.compile(
        r"\b(sk-[A-Za-z0-9_\-]{20,}|sk-ant-[A-Za-z0-9_\-]{10,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9\-]{10,}|AIza[0-9A-Za-z_\-]{30,})")),
    ("exfil-link", re.compile(r"!\[[^\]]*\]\(\s*https?://[^)\s]*\?[^)\s]*\)")),
    ("raw-html", re.compile(r"<\s*(script|iframe|img|object|embed|form|meta|link|style)\b|<!--", re.I)),
    ("encoded-blob", re.compile(r"[A-Za-z0-9+/=_\-]{200,}")),
    ("rule-file", re.compile(r"\b(CLAUDE\.md|brain\.toml|settings(\.local)?\.json|MEMORY\.md|charter)\b", re.I)),
]

# Rules that also apply to what an agent *reads*. rule-file and role-marker are too noisy there.
INPUT_RULES = {"override", "addressed-to-ai", "secrecy", "template-token", "exfil-link"}


def _excerpt(text: str, m: re.Match) -> str:
    a, b = max(0, m.start() - 30), min(len(text), m.end() + 30)
    return text[a:b].encode("unicode_escape").decode("ascii")[:200]


def scan_text(text: str, where: str, *, input_mode: bool = False) -> list[Hit]:
    hits: list[Hit] = []
    if not text:
        return hits
    m = INVISIBLE.search(text)
    if m:
        hits.append(Hit("invisible-unicode", where, _excerpt(text, m)))
    if not input_mode:
        odd = [c for c in text if unicodedata.category(c) in ("Cc", "Co", "Cn") and c not in "\n\t\r"]
        if odd:
            hits.append(Hit("control-char", where, repr("".join(odd[:5]))))
    seen = set()
    for name, rx in RULES:
        if input_mode and name not in INPUT_RULES:
            continue
        if name in seen:
            continue
        m = rx.search(text)
        if m:
            seen.add(name)
            hits.append(Hit(name, where, _excerpt(text, m)))
    return hits


