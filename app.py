import os
import re
import json
import tempfile
from collections import Counter
from flask import Flask, request, jsonify, render_template
import PyPDF2
import google.generativeai as genai
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

app = Flask(__name__)
# Vercel uses /tmp for temporary storage
app.config['UPLOAD_FOLDER'] = tempfile.gettempdir()
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024

# Configure Gemini
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
if GOOGLE_API_KEY:
    genai.configure(api_key=GOOGLE_API_KEY)
    model = genai.GenerativeModel('gemini-1.5-flash')
else:
    model = None

# ─────────────────────────────────────────────
#  SKILL LIBRARY
# ─────────────────────────────────────────────
TECH_SKILLS = [
    # Languages
    "python", "java", "javascript", "typescript", "c++", "c#", "go", "rust",
    "ruby", "php", "swift", "kotlin", "scala", "r", "matlab", "bash", "sql",
    # Web / Frontend
    "html", "css", "react", "angular", "vue", "next.js", "nuxt", "svelte",
    "bootstrap", "tailwind", "jquery", "webpack", "vite",
    # Backend / Frameworks
    "flask", "django", "fastapi", "express", "spring", "laravel", "rails",
    "node.js", "nodejs", "graphql", "rest", "restful", "microservices",
    # Data / ML / AI
    "machine learning", "deep learning", "nlp", "computer vision",
    "tensorflow", "pytorch", "keras", "scikit-learn", "pandas", "numpy",
    "matplotlib", "seaborn", "opencv", "transformers", "hugging face",
    "llm", "gpt", "bert", "fine-tuning", "rag", "langchain",
    # Data Engineering
    "spark", "hadoop", "kafka", "airflow", "dbt", "etl", "data pipeline",
    # Databases
    "mysql", "postgresql", "mongodb", "redis", "sqlite", "cassandra",
    "elasticsearch", "firebase", "dynamodb", "oracle",
    # Cloud & DevOps
    "aws", "azure", "gcp", "docker", "kubernetes", "terraform", "ansible",
    "jenkins", "github actions", "ci/cd", "linux", "nginx",
    # Tools
    "git", "github", "jira", "confluence", "figma", "postman",
    # Soft skills
    "communication", "teamwork", "leadership", "problem solving",
    "critical thinking", "agile", "scrum", "time management",
]

GENERIC_PHRASES = [
    "results-driven", "self-motivated", "team player", "detail-oriented",
    "hard-working", "go-getter", "passionate", "dynamic", "proactive",
    "synergy", "leverage", "cutting-edge", "innovative", "thought leader",
    "best practices", "utilize", "value-added", "paradigm shift",
    "fast-paced environment", "outside the box", "hit the ground running",
    "proven track record", "strong work ethic", "excellent communication skills",
    "responsible for", "worked on", "helped with", "assisted in",
]

ROBOTIC_PATTERNS = [
    r"responsible for \w+ing",
    r"assisted (?:in|with) \w+ing",
    r"helped (?:to )?\w+",
    r"worked on \w+",
    r"participated in \w+",
    r"was involved in",
    r"tasked with \w+ing",
]

# ─────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────
def clean_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s\+\#\.]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokenize(text: str) -> list[str]:
    return [w for w in clean_text(text).split() if len(w) > 1]


def extract_pdf_text(file_path: str) -> str:
    text = ""
    try:
        with open(file_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    except Exception as e:
        text = ""
    return text


def extract_skills(text: str) -> list[str]:
    lower = text.lower()
    found = []
    for skill in TECH_SKILLS:
        pattern = r"\b" + re.escape(skill) + r"\b"
        if re.search(pattern, lower):
            found.append(skill)
    return list(set(found))


def keyword_overlap(resume_tokens: list, jd_tokens: list) -> float:
    """TF-IDF-lite: weighted keyword overlap."""
    jd_counter = Counter(jd_tokens)
    resume_set = set(resume_tokens)
    # Weight by frequency in JD
    total_weight = sum(jd_counter.values())
    matched_weight = sum(v for k, v in jd_counter.items() if k in resume_set)
    if total_weight == 0:
        return 0.0
    return matched_weight / total_weight


def check_formatting(resume_text: str) -> dict:
    issues = []
    score = 30  # base

    # Check for contact info presence
    has_email = bool(re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", resume_text))
    has_phone = bool(re.search(r"(\+?\d[\d\s\-\(\)]{7,}\d)", resume_text))
    has_linkedin = bool(re.search(r"linkedin\.com", resume_text, re.I))

    if has_email:
        score += 15
    else:
        issues.append("Missing email address")

    if has_phone:
        score += 10
    else:
        issues.append("Missing phone number")

    if has_linkedin:
        score += 5
    else:
        issues.append("Consider adding LinkedIn profile")

    # Section checks
    sections = ["experience", "education", "skills", "summary", "objective", "projects"]
    found_sections = [s for s in sections if s in resume_text.lower()]
    section_score = min(len(found_sections) * 5, 25)
    score += section_score
    if len(found_sections) < 3:
        issues.append("Add standard sections: Experience, Education, Skills")

    # Length check
    word_count = len(resume_text.split())
    if 200 <= word_count <= 1000:
        score += 10
    elif word_count < 200:
        score += 3
        issues.append("Resume seems too short. Expand on your experience.")
    else:
        score += 7
        issues.append("Resume might be too long. ATS prefers 1-2 pages.")

    # Bullet points
    bullet_count = resume_text.count("•") + resume_text.count("-") + resume_text.count("*")
    if bullet_count >= 5:
        score += 5

    return {"score": min(score, 100), "issues": issues, "found_sections": found_sections}


def calculate_ats_score(resume_text: str, jd_text: str) -> dict:
    resume_tokens = tokenize(resume_text)
    jd_tokens = tokenize(jd_text)

    # 1. Keyword match (40%)
    kw_overlap = keyword_overlap(resume_tokens, jd_tokens)
    kw_score = round(kw_overlap * 40)

    # 2. Skills match (30%)
    resume_skills = set(extract_skills(resume_text))
    jd_skills = set(extract_skills(jd_text))
    if jd_skills:
        skill_ratio = len(resume_skills & jd_skills) / len(jd_skills)
    else:
        skill_ratio = 0.5
    skill_score = round(skill_ratio * 30)

    # 3. Formatting (30%)
    fmt = check_formatting(resume_text)
    fmt_score = round(fmt["score"] * 0.30)

    total = min(kw_score + skill_score + fmt_score, 100)
    return {
        "total": total,
        "keyword_score": kw_score,
        "skill_score": skill_score,
        "formatting_score": fmt_score,
        "formatting_issues": fmt["issues"],
    }


def match_percentage(resume_text: str, jd_text: str) -> float:
    resume_tokens = set(tokenize(resume_text))
    jd_tokens = set(tokenize(jd_text))
    if not jd_tokens:
        return 0.0
    overlap = resume_tokens & jd_tokens
    return round((len(overlap) / len(jd_tokens)) * 100, 1)


def missing_skills(resume_text: str, jd_text: str) -> list[str]:
    resume_skills = set(extract_skills(resume_text))
    jd_skills = set(extract_skills(jd_text))
    return sorted(jd_skills - resume_skills)


def detect_ai_writing(resume_text: str) -> dict:
    lower = resume_text.lower()
    generic_count = sum(1 for phrase in GENERIC_PHRASES if phrase in lower)
    robotic_count = sum(1 for pat in ROBOTIC_PATTERNS if re.search(pat, lower))

    sentences = [s.strip() for s in re.split(r"[.!?]", resume_text) if len(s.strip()) > 20]
    total = len(sentences)

    # Sentence-length variance (low variance = robotic)
    lengths = [len(s.split()) for s in sentences] if sentences else [10]
    mean_len = sum(lengths) / len(lengths)
    variance = sum((l - mean_len) ** 2 for l in lengths) / max(len(lengths), 1)
    low_variance = variance < 15

    # Repetitive starters
    starters = [s.split()[0].lower() for s in sentences if s.split()]
    starter_counter = Counter(starters)
    most_common_starter_ratio = (starter_counter.most_common(1)[0][1] / max(len(starters), 1)
                                  if starters else 0)
    repetitive_starters = most_common_starter_ratio > 0.35

    score = generic_count * 2 + robotic_count * 3
    if low_variance:
        score += 5
    if repetitive_starters:
        score += 4

    if score >= 10:
        level = "High"
    elif score >= 5:
        level = "Medium"
    else:
        level = "Low"

    flagged_phrases = [p for p in GENERIC_PHRASES if p in lower]
    return {
        "level": level,
        "score": score,
        "flagged_phrases": flagged_phrases[:8],
        "low_variance_sentences": low_variance,
        "repetitive_starters": repetitive_starters,
    }


def generate_suggestions(resume_text: str, jd_text: str, ats_result: dict) -> list[str]:
    """Generates actionable suggestions using Gemini (if available) or rule-based fallback."""
    if model:
        try:
            prompt = f"""
            As an expert ATS optimization consultant, analyze this resume against the job description.
            Resume: {resume_text[:4000]}
            Job Description: {jd_text[:2000]}
            ATS Score: {ats_result['total']}/100

            Provide exactly 6-7 concise, high-impact suggestions to improve the ATS score and match.
            Start each suggestion with an appropriate emoji.
            Keep each suggestion under 15 words.
            Output ONLY as a JSON list of strings like ["emoji Suggestion 1", "emoji Suggestion 2"].
            """
            response = model.generate_content(prompt)
            text = response.text
            match = re.search(r'\[.*\]', text, re.DOTALL)
            if match:
                return json.loads(match.group())
        except Exception as e:
            print(f"Gemini Error (Suggestions): {e}")

    # Fallback to rule-based suggestions
    suggestions = []
    if ats_result["keyword_score"] < 20:
        suggestions.append("🔑 Add more keywords from the job description to your Experience section.")
    missing = missing_skills(resume_text, jd_text)
    if missing:
        suggestions.append(f"📚 Highlight these missing skills: {', '.join(missing[:3])}.")
    if ats_result["formatting_issues"]:
        suggestions.append(f"📋 Fix: {ats_result['formatting_issues'][0]}")
    if not re.search(r"(increased|improved|reduced|achieved)", resume_text.lower()):
        suggestions.append("📈 Use quantifiable metrics (%, $) to describe your achievements.")
    if len(resume_text.split()) < 300:
        suggestions.append("📝 Your resume is too short; elaborate more on your project impact.")
    
    return suggestions[:7]


def humanize_text(resume_text: str) -> str:
    """Rewrites text to sound more natural using Gemini (if available) or rule-based fallback."""
    if model:
        try:
            prompt = f"""
            Rewrite the following resume text to sound more human, professional, and impact-oriented.
            Remove robotic phrases like 'responsible for' or 'assisted in'.
            Use active verbs and keep it concise.
            Text: {resume_text}
            Output only the rewritten text.
            """
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            print(f"Gemini Error (Humanize): {e}")

    # Fallback to rule-based humanizer
    text = resume_text
    replacements = [
        (r"(?i)responsible for (\w+ing)", r"Led \1"),
        (r"(?i)was responsible for (\w+ing)", r"Drove \1"),
        (r"(?i)assisted (?:in|with) (\w+ing)", r"Supported \1"),
        (r"(?i)helped (?:to )?(\w+)", r"Enabled \1"),
        (r"(?i)worked on (\w+)", r"Developed \1"),
        (r"(?i)utilized", "used"),
        (r"(?i)leverage[d]?", "used"),
    ]
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text)
    return text


# ─────────────────────────────────────────────
#  ROUTES
# ─────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/analyze", methods=["POST"])
def analyze():
    if "resume" not in request.files:
        return jsonify({"error": "No resume file uploaded."}), 400

    resume_file = request.files["resume"]
    jd_text = request.form.get("job_description", "").strip()

    if resume_file.filename == "":
        return jsonify({"error": "No file selected."}), 400

    if not resume_file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files are supported."}), 400

    if not jd_text:
        return jsonify({"error": "Job description cannot be empty."}), 400

    # Save uploaded file to temp
    filename = "resume_" + re.sub(r'[^a-zA-Z0-9]', '', resume_file.filename) + ".pdf"
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    resume_file.save(file_path)

    # Extract text
    resume_text = extract_pdf_text(file_path)
    if not resume_text.strip():
        return jsonify({"error": "Could not extract text from PDF. Make sure it's not a scanned image."}), 400

    # Run analysis
    ats = calculate_ats_score(resume_text, jd_text)
    match_pct = match_percentage(resume_text, jd_text)
    missing = missing_skills(resume_text, jd_text)
    suggestions = generate_suggestions(resume_text, jd_text, ats)
    ai_detection = detect_ai_writing(resume_text)
    resume_skills = extract_skills(resume_text)
    jd_skills = extract_skills(jd_text)

    return jsonify({
        "ats_score": ats["total"],
        "breakdown": {
            "keyword": ats["keyword_score"],
            "skills": ats["skill_score"],
            "formatting": ats["formatting_score"],
        },
        "match_percentage": match_pct,
        "resume_skills": sorted(resume_skills),
        "jd_skills": sorted(jd_skills),
        "missing_skills": missing,
        "suggestions": suggestions,
        "ai_detection": ai_detection,
        "formatting_issues": ats["formatting_issues"],
    })


@app.route("/humanize", methods=["POST"])
def humanize():
    data = request.get_json()
    if not data or "text" not in data:
        return jsonify({"error": "No text provided."}), 400

    original = data["text"].strip()
    if not original:
        return jsonify({"error": "Text is empty."}), 400

    humanized = humanize_text(original)
    return jsonify({"original": original, "humanized": humanized})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
