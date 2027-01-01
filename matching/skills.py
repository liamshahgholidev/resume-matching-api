"""A versioned, deliberately limited technical-skill dictionary."""
import re
import unicodedata

ONTOLOGY_VERSION = "1.0"

# Patterns are fixed by the application, never user-provided regexes.
ALIASES = {
    "Python": ("python", "python 3"),
    "Django": ("django",),
    "Django REST Framework": ("django rest framework", "drf"),
    "FastAPI": ("fastapi", "fast api"),
    "Flask": ("flask",),
    "JavaScript": ("javascript", "js"),
    "TypeScript": ("typescript", "ts"),
    "Node.js": ("node.js", "nodejs", "node js"),
    "React": ("react", "react.js", "reactjs"),
    "Next.js": ("next.js", "nextjs"),
    "Vue": ("vue", "vue.js", "vuejs"),
    "HTML": ("html", "html5"),
    "CSS": ("css", "css3"),
    "Tailwind CSS": ("tailwind css", "tailwind"),
    "Go": ("golang", "go language", "go programming"),
    "Java": ("java",),
    "C++": ("c++",),
    "C#": ("c#", "c sharp"),
    ".NET": (".net", "dotnet"),
    "Rust": ("rust",),
    "PHP": ("php",),
    "Ruby": ("ruby",),
    "SQL": ("sql",),
    "PostgreSQL": ("postgresql", "postgres", "psql"),
    "MySQL": ("mysql",),
    "SQLite": ("sqlite",),
    "MongoDB": ("mongodb", "mongo db"),
    "Redis": ("redis",),
    "Celery": ("celery",),
    "RabbitMQ": ("rabbitmq", "rabbit mq"),
    "Kafka": ("kafka", "apache kafka"),
    "Docker": ("docker",),
    "Docker Compose": ("docker compose", "docker-compose"),
    "Kubernetes": ("kubernetes", "k8s"),
    "Linux": ("linux",),
    "Nginx": ("nginx",),
    "Git": ("git",),
    "GitHub Actions": ("github actions",),
    "CI/CD": ("ci/cd", "continuous integration", "continuous delivery", "continuous deployment"),
    "REST API": ("rest api", "restful api", "rest apis", "restful apis"),
    "GraphQL": ("graphql",),
    "JWT": ("jwt", "json web token", "json web tokens"),
    "OAuth 2.0": ("oauth 2.0", "oauth2", "oauth 2"),
    "Pytest": ("pytest",),
    "Unit testing": ("unit testing", "unit tests"),
    "NumPy": ("numpy",),
    "Pandas": ("pandas",),
    "PyTorch": ("pytorch",),
    "TensorFlow": ("tensorflow",),
    "scikit-learn": ("scikit-learn", "scikit learn", "sklearn"),
    "MNE-Python": ("mne-python", "mne python"),
    "AWS": ("aws", "amazon web services"),
    "Azure": ("azure", "microsoft azure"),
    "Google Cloud": ("google cloud", "gcp"),
}

# Skip nested less-specific matches when the longer distinct phrase is recognized.
PATTERNS = [(re.compile(r"(?<![\w+#.])" + re.escape(alias) + r"(?![\w+#])"), label)
            for label, aliases in ALIASES.items() for alias in aliases]


def detect_skills(text: str) -> list[str]:
    normalized = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    matches = [(m.start(), m.end(), label) for pattern, label in PATTERNS for m in pattern.finditer(normalized)]
    selected = []
    for start, end, label in sorted(matches, key=lambda x: (x[0], -(x[1]-x[0]), x[2])):
        if not selected or start >= selected[-1][1]:
            selected.append((start, end, label))
    return sorted({label for _, _, label in selected}, key=str.casefold)


def score_skills(resume_skills, target_skills):
    # Defense in depth for worker input; results contain canonical names only.
    known = set(ALIASES)
    resume = set(resume_skills) & known
    target = set(target_skills) & known
    matched = sorted(resume & target, key=str.casefold)
    missing = sorted(target - resume, key=str.casefold)
    coverage = round(100 * len(matched) / len(target), 1) if target else None
    return {
        "method": "recognized_skill_coverage",
        "ontology_version": ONTOLOGY_VERSION,
        "status": "scored" if target else "no_recognized_target_skills",
        "skill_coverage_percent": coverage,
        "matched_count": len(matched),
        "target_skill_count": len(target),
        "matched_skills": matched,
        "missing_skills": missing,
        "note": "Keyword mentions are not evidence of proficiency. Coverage is not a hiring decision or employability prediction.",
    }
