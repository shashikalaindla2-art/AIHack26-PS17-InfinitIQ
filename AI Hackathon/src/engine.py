import os
import pickle
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics.pairwise import cosine_similarity
from src.kaggle_loader import load_civic_dataset
from src.preprocess import mask_pii, normalize_text

DEPT_TRANSLATIONS = {
    "Water Supply": ("Water Supply & Municipal Engineering", "నీటి సరఫరా మరియు మున్సిపల్ ఇంజనీరింగ్ శాఖ"),
    "Electricity": ("Electricity & Street Lighting Wing", "విద్యుత్ మరియు వీధి దీపాల విభాగం"),
    "Sanitation & Waste": ("Sanitation & Solid Waste Management", "పారిశుద్ధ్యం మరియు ఘన వ్యర్థాల నిర్వహణ శాఖ"),
    "Roads & Infrastructure": ("Roads, Bridges & Civic Works", "రహదారులు మరియు మౌలిక సదుపాయాల శాఖ"),
    "Public Health": ("District Medical & Public Health Office", "జిల్లా వైద్య మరియు ప్రజారోగ్య శాఖ"),
}

URGENCY_KEYWORDS = {
    "shock": 25,
    "live wire": 25,
    "electric wire": 22,
    "manhole": 24,
    "accident": 18,
    "dengue": 22,
    "fever": 15,
    "contaminated": 18,
    "dirty": 12,
    "sparking": 18,
    "overflowing": 14,
    "children": 12,
    "kids": 12,
    "school": 10,
    "urgent": 8,
    "ప్రమాదకరంగా": 20,
    "దోమలు": 15,
}


class GrievanceRouter:
    def __init__(self):
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            max_features=4000,
            sublinear_tf=True,
        )
        self.dept_clf = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)
        self.subcat_clf = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)
        self.history_texts = []
        self.history_ids = []
        self.history_wards = []
        self.history_matrix = None

    def fit(self, df: pd.DataFrame):
        norm_texts = [normalize_text(t) for t in df["complaint_text"]] 
        X = self.vectorizer.fit_transform(norm_texts)
        self.dept_clf.fit(X, df["department"])
        self.subcat_clf.fit(X, df["sub_category"])
        self.history_texts = [mask_pii(t) for t in df["complaint_text"].tolist()]
        self.history_ids = df["complaint_id"].tolist()
        self.history_wards = df["ward"].tolist()
        self.history_matrix = X
        return self

    def compute_urgency(self, raw_text: str, department: str) -> tuple[int, str, int]:
        norm = normalize_text(raw_text)
        score = 52
        if department in ("Electricity", "Public Health"):
            score += 10
        for kw, boost in URGENCY_KEYWORDS.items():
            if kw in norm:
                score += boost
        score = max(20, min(99, score))
        if score >= 85:
            return score, "CRITICAL", 6
        if score >= 70:
            return score, "HIGH", 24
        if score >= 50:
            return score, "MEDIUM", 48
        return score, "LOW", 72

    def explain_routing(self, vec, predicted_dept: str, top_k: int = 5) -> list[str]:
        classes = list(self.dept_clf.classes_)
        class_idx = classes.index(predicted_dept)
        coefs = self.dept_clf.coef_[class_idx]
        feature_names = self.vectorizer.get_feature_names_out()
        nonzero_cols = vec.nonzero()[1]
        scored = []
        for col in nonzero_cols:
            contrib = float(vec[0, col] * coefs[col])
            if contrib > 0:
                scored.append((feature_names[col], contrib))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [term for term, _ in scored[:top_k]]

    def find_duplicates(self, vec, ward: str, threshold: float = 0.42) -> list[dict]:
        if self.history_matrix is None or self.history_matrix.shape[0] == 0:
            return []
        sims = cosine_similarity(vec, self.history_matrix).ravel()
        top_indices = np.argsort(sims)[::-1][:5]
        matches = []
        for idx in top_indices:
            sim_score = float(sims[idx])
            same_ward = (self.history_wards[idx] == ward)
            adjusted = sim_score + (0.08 if same_ward else 0.0)
            if adjusted >= threshold:
                matches.append(
                    {
                        "complaint_id": self.history_ids[idx],
                        "ward": self.history_wards[idx],
                        "similarity": round(min(0.99, adjusted), 3),
                        "snippet": self.history_texts[idx][:120],
                    }
                )
        return matches[:3]

    def predict(self, complaint_text: str, ward: str = "Ward 1 - Kallur") -> dict:
        masked_text = mask_pii(complaint_text)
        norm_text = normalize_text(complaint_text)
        vec = self.vectorizer.transform([norm_text])

        dept_probs = self.dept_clf.predict_proba(vec)[0]
        best_idx = int(np.argmax(dept_probs))
        department = str(self.dept_clf.classes_[best_idx])
        confidence = round(float(dept_probs[best_idx]), 3)
        sub_category = str(self.subcat_clf.predict(vec)[0])

        urgency_score, priority_tier, sla_hours = self.compute_urgency(complaint_text, department)
        key_phrases = self.explain_routing(vec, department)
        duplicates = self.find_duplicates(vec, ward)

        en_dept, te_dept = DEPT_TRANSLATIONS.get(department, (department, department))
        ack_en = (
            f"Acknowledgement: Your grievance in {ward} has been routed to {en_dept} "
            f"({sub_category}) under {priority_tier} priority. Expected resolution SLA: {sla_hours} hours."
        )
        ack_te = (
            f"రసీదు: {ward} ప్రాంతానికి సంబంధించిన మీ ఫిర్యాదు {te_dept} ({sub_category}) కు "
            f"{priority_tier} ప్రాధాన్యతతో పంపబడింది. పరిష్కార గడువు (SLA): {sla_hours} గంటలు."
        )

        return {
            "masked_text": masked_text,
            "department": department,
            "sub_category": sub_category,
            "confidence": confidence,
            "urgency_score": urgency_score,
            "priority_tier": priority_tier,
            "sla_hours": sla_hours,
            "key_phrases": key_phrases,
            "duplicates": duplicates,
            "is_duplicate": len(duplicates) > 0,
            "ack_english": ack_en,
            "ack_telugu": ack_te,
        }

    def save(self, model_path: str = "models/grievance_router.pkl"):
        os.makedirs(os.path.dirname(model_path), exist_ok=True)
        with open(model_path, "wb") as f:
            pickle.dump(self, f)

    @classmethod
    def load(cls, model_path: str = "models/grievance_router.pkl") -> "GrievanceRouter":
        with open(model_path, "rb") as f:
            return pickle.load(f)
