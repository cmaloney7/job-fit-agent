"""
Phase 6 search criteria. Edit this file as your target list shifts --
nothing else in the pipeline needs to change.
"""

TITLES = [
    "QA Engineering Manager",
    "Manager Quality Engineering",
    "Senior Manager Test Engineering",
    "Manager Engineering QA",
    "Director of Quality Engineering",
    "Head of QA",
    "QA Engineer III",
    "Senior QA Engineer",
    "Staff QA Automation Engineer",
]

QUERY_SUFFIX = "software automation job careers remote"

LOCATIONS = [
    "Remote",
    "Charleson, SC",
    "San Diego CA",
]

COMP_FLOOR_USD = 160_000
MAX_POSTING_AGE_DAYS = 30
SENIORITY_RANGE = "QA Engineer III through Director, Quality/Test Engineering"
MUST_BE_REMOTE_OR_WEST_COAST = True

POSITIVE_SIGNALS = [
    "greenfield QA function or team build-out",
    "AI-native or AI-enabled testing tooling",
    "regulated industry experience relevant (healthcare, finance, travel, insurance)",
    "people leadership or technical lead scope",
]

NEGATIVE_SIGNALS = [
    "pure manual QA execution role with no automation component",
    "requires on-site presence outside Seattle/Charleston/San Diego with no remote option",
    "comp below floor based on posted range",
]

HARD_DISQUALIFIERS = [
    "medical device",
    "fda",
    "iec 62304",
    "510(k)",
    "embedded",
    "hardware-in-the-loop",
    "in-vehicle",
    "oracle jd edwards",
    "hyperion epm",
    "sap",
]

SCORE_THRESHOLD = 50
