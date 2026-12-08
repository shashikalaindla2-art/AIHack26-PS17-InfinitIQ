import re

OFFENSIVE_WORDS = {
    "idiot", "stupid", "fool", "dumb", "moron", "bastard", "shit", "fuck",
    "damn", "crap", "useless", "scam", "corrupt", "bitch", "jerk", "loser",
    "వెధవ", "దద్దమ్మ", "మూర్ఖుడు", "చేతకాని", "బూతు", "లఫంగి"
}

LIFE_SAFETY_TERMS = {
    "live wire", "electric wire", "sparking", "shock", "fire", "collapse",
    "accident", "drowning", "bleeding", "unconscious", "gas leak", "manhole",
    "open manhole", "short circuit", "explosion", "falling", "deep pit",
    "ప్రమాదం", "షాక్", "కరెంట్ తీగ", "మంటలు", "కూలిపోయింది"
}

HEALTH_ESSENTIAL_TERMS = {
    "dengue", "malaria", "fever", "contaminated", "sewage", "cholera",
    "hospital", "clinic", "drinking water", "no water", "powercut", "outage",
    "transformer", "flood", "waterlogging", "overflow", "school", "children",
    "kids", "elderly", "ambulance", "నీళ్లు", "కరెంట్", "డ్రైనేజీ", "దోమలు", "ఆసుపత్రి"
}

ESCALATION_WORSENING_TERMS = {
    "spreading", "worsening", "increasing", "days", "week", "again", "repeated",
    "multiple", "entire street", "whole colony", "many families", "hundreds",
    "రోజులుగా", "పెరిగాయి", "మొత్తం కాలనీ"
}

DEPT_TELUGU_NAMES = {
    "Water Supply": "నీటి సరఫరా (Water Supply)",
    "Electricity": "విద్యుత్ (Electricity)",
    "Roads & Infrastructure": "రహదారులు మరియు మౌలిక సదుపాయాలు (Roads & Infrastructure)",
    "Sanitation & Waste": "పారిశుద్ధ్యం మరియు వ్యర్థాల నిర్వహణ (Sanitation & Waste)",
    "Public Health": "ప్రజారోగ్యం (Public Health)",
    "Police and Public Safety": "పోలీస్ మరియు ప్రజా భద్రత (Police & Public Safety)",
    "Education": "విద్య (Education)",
    "Municipal Administration": "మున్సిపల్ పరిపాలన (Municipal Administration)",
    "Other / Unclassified": "సాధారణ పరిపాలన (General Administration)",
}


def detect_inappropriate_language(text: str) -> dict:
    low = (text or "").lower()
    tokens = set(re.findall(r"[\w\u0C00-\u0C7F]+", low))
    matched = sorted(tokens.intersection(OFFENSIVE_WORDS))
    return {
        "flagged": len(matched) > 0,
        "matched_terms": matched,
        "warning_en": (
            "Please maintain respectful and constructive language before submitting. "
            "Offensive or abusive terms were detected; your message has not been submitted yet."
        ),
        "warning_te": (
            "దయచేసి సమర్పించే ముందు మర్యాదపూర్వక భాషను ఉపయోగించండి. "
            "అభ్యంతరకర పదాలు గుర్తించబడ్డాయి; మీ ఫిర్యాదు ఇంకా సమర్పించబడలేదు."
        ),
    }


def evaluate_risk_and_priority(
    title: str,
    description: str,
    dept: str,
    base_ml_score: int,
    has_photo: bool = False,
    affected_count: int = 1,
    emergency_flag: bool = False,
) -> dict:
    combined = f"{title} {description}".lower()
    score = float(base_ml_score or 50)
    factors = []

    life_hits = [t for t in LIFE_SAFETY_TERMS if t in combined]
    health_hits = [t for t in HEALTH_ESSENTIAL_TERMS if t in combined]
    worse_hits = [t for t in ESCALATION_WORSENING_TERMS if t in combined]

    if emergency_flag:
        score = max(score + 20, 90)
        factors.append("Citizen flagged urgent safety/health hazard (pending officer verification)")
    if life_hits:
        score += min(28, 12 * len(life_hits))
        factors.append(f"Potential life/public safety risk indicators: {', '.join(life_hits[:3])}")
    if health_hits:
        score += min(18, 6 * len(health_hits))
        factors.append(f"Essential service / public health impact: {', '.join(health_hits[:3])}")
    if worse_hits:
        score += min(12, 4 * len(worse_hits))
        factors.append(f"Time-sensitivity / worsening progression signals: {', '.join(worse_hits[:2])}")
    if affected_count > 1:
        score += min(15, (affected_count - 1) * 4)
        factors.append(f"Multiple citizens/reports affected in same locality ({affected_count} linked reports)")
    if has_photo:
        score += 4
        factors.append("Visual evidence attached for faster field verification")
    if dept in ("Electricity", "Public Health", "Police and Public Safety"):
        score += 5
        factors.append(f"High-sensitivity public service department ({dept})")

    final_score = int(round(max(15, min(99, score))))
    if final_score >= 85:
        priority = "CRITICAL"
    elif final_score >= 68:
        priority = "HIGH"
    elif final_score >= 45:
        priority = "MEDIUM"
    else:
        priority = "LOW"

    if not factors:
        factors.append(f"Standard civic service request routed to {dept} based on ML text classification")

    explanation = f"Risk Score {final_score}/100 ({priority}): " + "; ".join(factors) + "."
    return {
        "priority": priority,
        "score": final_score,
        "factors": factors,
        "explanation": explanation,
    }


def build_bilingual_acknowledgement(cid: str, dept: str, priority: str, sla_due: str) -> dict:
    te_dept = DEPT_TELUGU_NAMES.get(dept, dept)
    en_msg = (
        f"Your complaint has been successfully registered. Your complaint has been forwarded to the {dept}. "
        f"Complaint ID: {cid} | Risk Priority: {priority} | Target SLA Deadline: {sla_due}."
    )
    te_msg = (
        f"మీ ఫిర్యాదు విజయవంతంగా నమోదు చేయబడింది. మీ ఫిర్యాదు {te_dept} శాఖకు పంపబడింది. "
        f"ఫిర్యాదు ID: {cid} | ప్రాధాన్యత: {priority} | SLA గడువు: {sla_due}."
    )
    return {"en": en_msg, "te": te_msg}


def generate_ai_response(title: str, description: str, dept: str, priority: str, status: str, cid: str = "") -> dict:
    desc_low = (description or "").lower()
    is_emergency_risk = any(k in desc_low for k in LIFE_SAFETY_TERMS) or priority == "CRITICAL"

    if is_emergency_risk:
        en_body = (
            f"Priority Alert Logged: Complaint {cid} ({title or dept}) is queued under {priority} risk for {dept} ({status}). "
            f"Note: JanaSeva is not an emergency-response service and has not dispatched emergency responders—please call 112, 108, or 100 immediately if life is in danger."
        )
        te_body = (
            f"హెచ్చరిక నమోదు: మీ ఫిర్యాదు {cid} ({dept}) {priority} ప్రాధాన్యతతో '{status}' స్థితిలో ఉంది. "
            f"గమనిక: జనసేవ అత్యవసర సేవ కాదు—ప్రాణాపాయం ఉంటే వెంటనే 112, 108 లేదా 100 కు కాల్ చేయండి."
        )
    else:
        en_body = (
            f"Complaint {cid} regarding '{title or 'civic service'}' is assigned to {dept} ({priority} priority) with status '{status}'. "
            f"Concerned officers will update progress and resolution notes on your live tracking timeline."
        )
        te_body = (
            f"మీ ఫిర్యాదు {cid} ({dept}, ప్రాధాన్యత: {priority}) ప్రస్తుతం '{status}' స్థితిలో ఉంది. "
            f"సంబంధిత అధికారులు పురోగతిని మీ ట్రాకింగ్ పేజీలో అప్‌డేట్ చేస్తారు."
        )

    return {"en": en_body, "te": te_body, "emergency_alert": is_emergency_risk}


def compute_flood_risk_score(area_name: str, complaint_count: int, avg_urgency: float, rainfall_mm: float, drainage_score: float) -> dict:
    rain_factor = min(40.0, (max(0.0, rainfall_mm) / 120.0) * 40.0)
    drain_factor = min(30.0, max(0.0, (100.0 - max(0.0, min(100.0, drainage_score))) * 0.30))
    hist_factor = min(20.0, complaint_count * 2.5)
    urg_factor = min(10.0, max(0.0, (avg_urgency or 50.0) / 10.0))
    risk = int(round(max(5.0, min(99.0, rain_factor + drain_factor + hist_factor + urg_factor))))

    if risk >= 75:
        level, action = "CRITICAL", "Immediate pre-monsoon drain desilting, pump standby & field inspection alert"
    elif risk >= 55:
        level, action = "HIGH", "Priority storm-drain clearance and municipal ward officer inspection"
    elif risk >= 35:
        level, action = "MEDIUM", "Scheduled drain maintenance and waterlogging watch"
    else:
        level, action = "LOW", "Routine monitoring and periodic culvert check"

    return {
        "area": area_name,
        "risk_score": risk,
        "risk_level": level,
        "recommended_action": action,
        "rainfall_mm": rainfall_mm,
        "drainage_score": drainage_score,
        "simulated": True,
    }


def answer_chatbot_doubt(question: str, lang: str = "en") -> dict:
    q = (question or "").strip().lower()
    if any(w in q for w in ["track", "status", "id", "janaseva-"]):
        ans_en = "Open 'Track Complaint' from the top bar and enter your unique ID (for example JANASEVA-2026-0001) to view live progress stages, SLA deadline, officer updates, and download your receipt."
        ans_te = "'Track Complaint' పేజీలో మీ ప్రత్యేక ID (ఉదా: JANASEVA-2026-0001) నమోదు చేసి లైవ్ స్థితి, SLA గడువు మరియు రసీదు పొందవచ్చు."
    elif any(w in q for w in ["priority", "critical", "high", "risk", "urgent"]):
        ans_en = "JanaSeva AI evaluates life-safety risks, service disruption, affected citizens, and time sensitivity to assign CRITICAL, HIGH, MEDIUM, or LOW priority with a clear explanation and SLA deadline."
        ans_te = "జనసేవ AI ప్రజా భద్రత, సమస్య తీవ్రత మరియు ప్రభావిత పౌరుల ఆధారంగా CRITICAL, HIGH, MEDIUM లేదా LOW ప్రాధాన్యతను నిర్ణయిస్తుంది."
    elif any(w in q for w in ["duplicate", "merge", "master", "same issue"]):
        ans_en = "Similar complaints in the same ward are linked to a Master Incident using TF-IDF cosine similarity while keeping every individual complaint ID active."
        ans_te = "ఒకే ప్రాంతంలోని సారూప్య ఫిర్యాదులు మాస్టర్ ఇన్సిడెంట్‌కు అనుసంధానించబడతాయి; ప్రతి ఫిర్యాదు ID భద్రంగా ఉంటుంది."
    elif any(w in q for w in ["flood", "rain", "drain", "map", "hotspot"]):
        ans_en = "Open 'Flood & Hotspot Map' to inspect ward complaint clusters and adjust rainfall and drainage sliders to calculate flood risk scores (0-100) and preventive alerts."
        ans_te = "'Flood & Hotspot Map' లో వార్డుల వారీ ఫిర్యాదులు మరియు వర్షపాతం/డ్రైనేజీ ఆధారంగా వరద ముప్పు స్కోరు (0-100) చూడవచ్చు."
    elif any(w in q for w in ["emergency", "112", "108", "100", "shock", "fire", "danger"]):
        ans_en = "JanaSeva is not an emergency-response service. If life or property is in immediate danger, call 112, 108, or 100 immediately."
        ans_te = "జనసేవ అత్యవసర సేవ కాదు. తక్షణ ప్రమాదం ఉంటే వెంటనే 112, 108 లేదా 100 కు కాల్ చేయండి."
    else:
        ans_en = "Ask me how to submit a complaint in English or Telugu, check AI priority levels, track your Complaint ID, download a receipt, or inspect flood risk hotspots."
        ans_te = "ఇంగ్లీష్ లేదా తెలుగులో ఫిర్యాదు చేయడం, ప్రాధాన్యత స్థాయిలు, ఫిర్యాదు ID ట్రాకింగ్ లేదా రసీదు డౌన్‌లోడ్ గురించి అడగండి."

    return {"reply": ans_te if lang == "te" else ans_en, "en": ans_en, "te": ans_te}
