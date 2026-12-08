import re

PII_PATTERNS = [
    (re.compile(r"\b(?:\+91[-\s]?)?[6-9]\d{9}\b"), "[PHONE_REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL_REDACTED]"),
    (re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"), "[ID_REDACTED]"),
]

CODEMIX_MAP = {
    "nunchi": "for days",
    "nundi": "for days",
    "velagatledu": "streetlight fault not working",
    "velagadam": "streetlight",
    "meeda": "on",
    "pedda": "large",
    "guntalu": "potholes road",
    "pothole": "road pothole",
    "potholes": "road pothole",
    "neellu": "water supply",
    "neeru": "water supply",
    "nillu": "water supply",
    "tap": "water tap",
    "pipeline": "water pipeline",
    "leakage": "water pipe leak",
    "leak": "leakage",
    "current": "electricity power",
    "powercut": "power outage",
    "transformer": "electric transformer",
    "wire": "electric wire",
    "shock": "electric shock hazard",
    "street light": "streetlight",
    "lights": "streetlight",
    "chetha": "garbage waste",
    "garbage": "garbage waste",
    "dump": "garbage dump",
    "drainage": "sewage drainage",
    "drain": "sewage drainage",
    "gutter": "sewage overflow",
    "mosquito": "mosquito breeding health",
    "dengue": "dengue fever health",
    "fever": "disease fever health",
    "hospital": "public health hospital",
    "road": "road pothole",
    "guntalu": "potholes road",
    "pothole": "road pothole",
    "potholes": "road pothole",
    "bridge": "damaged bridge",
    "dog": "stray dogs menace",
    "dogs": "stray dogs menace",
    "నీళ్లు": "water supply",
    "నీటి": "water supply",
    "కరెంట్": "electricity power",
    "చెత్త": "garbage waste",
    "డ్రైనేజీ": "sewage drainage",
    "రోడ్డు": "road pothole",
    "గుంతలు": "road pothole",
    "ఆసుపత్రి": "public health hospital",
    "దోమలు": "mosquito breeding health",
}


def mask_pii(text: str) -> str:
    cleaned = str(text)
    for pattern, replacement in PII_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def normalize_text(text: str) -> str:
    masked = mask_pii(text).lower()
    tokens = re.findall(r"[\w\u0C00-\u0C7F]+", masked)
    expanded = []
    for tok in tokens:
        expanded.append(tok)
        if tok in CODEMIX_MAP:
            expanded.append(CODEMIX_MAP[tok])
    return " ".join(expanded)
