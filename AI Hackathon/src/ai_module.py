import re

OFFENSIVE_WORDS = {
    "fuck", "fucking", "fucker", "shit", "bullshit", "bitch", "bastard",
    "asshole", "dick", "cunt", "whore", "slut", "motherfucker", "mf",
    "idiot", "moron", "dumbass", "retard", "retarded", "scumbag",
    "వెధవ", "వెధవా", "దద్దమ్మ", "మూర్ఖుడు", "లఫంగి", "బూతు", "నా కొడకా", "లంజ", "పనికిమాలిన"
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
    "Agriculture & Rural Support": "వ్యవసాయం మరియు గ్రామీణ సహాయం (Agriculture & Rural Support)",
    "Municipal Administration": "మున్సిపల్ పరిపాలన (Municipal Administration)",
    "Other / Unclassified": "సాధారణ పరిపాలన (General Administration)",
}

SUPPORTED_LANGUAGES = {
    "en": ("English", "en-IN"),
    "te": ("Telugu (తెలుగు)", "te-IN"),
    "hi": ("Hindi (हिन्दी)", "hi-IN"),
    "ta": ("Tamil (தமிழ்)", "ta-IN"),
    "kn": ("Kannada (ಕನ್ನಡ)", "kn-IN"),
    "ml": ("Malayalam (മലയാളం)", "ml-IN"),
    "mr": ("Marathi (मराठी)", "mr-IN"),
    "bn": ("Bengali (বাংলা)", "bn-IN"),
    "gu": ("Gujarati (ગુજરાતી)", "gu-IN"),
    "pa": ("Punjabi (ਪੰਜਾਬੀ)", "pa-IN"),
    "or": ("Odia (ଓଡ଼ିଆ)", "or-IN"),
    "as": ("Assamese (অসমীয়া)", "as-IN"),
    "ur": ("Urdu (اردو)", "ur-IN"),
    "ne": ("Nepali (नेपाली)", "ne-IN"),
    "sa": ("Sanskrit (संस्कृतम्)", "hi-IN"),
    "es": ("Spanish (Español)", "es-ES"),
    "fr": ("French (Français)", "fr-FR"),
    "ar": ("Arabic (العربية)", "ar-SA"),
    "zh": ("Chinese (中文)", "zh-CN"),
    "ja": ("Japanese (日本語)", "ja-JP"),
    "de": ("German (Deutsch)", "de-DE"),
    "ru": ("Russian (Русский)", "ru-RU"),
}


def detect_inappropriate_language(text: str) -> dict:
    raw = text or ""
    raw_tokens = re.findall(r"[\w\u0C00-\u0C7F]+", raw)
    matched = []
    seen = set()
    for tok in raw_tokens:
        low_tok = tok.lower()
        if low_tok in OFFENSIVE_WORDS and low_tok not in seen:
            seen.add(low_tok)
            matched.append(tok)

    highlighted_html = raw
    for word in matched:
        pattern = re.compile(r"(?<![\w\u0C00-\u0C7F])(" + re.escape(word) + r")(?![\w\u0C00-\u0C7F])", re.IGNORECASE)
        highlighted_html = pattern.sub(r'<mark class="bg-warning text-dark fw-bold px-1 rounded">\1</mark>', highlighted_html)

    return {
        "flagged": len(matched) > 0,
        "matched_terms": matched,
        "highlighted_html": highlighted_html,
        "warning_en": "⚠️ Please use respectful language. Your complaint contains inappropriate words. Edit your complaint before submitting.",
        "warning_te": "⚠️ దయచేసి మర్యాదపూర్వక భాషను ఉపయోగించండి. మీ ఫిర్యాదులో అనుచిత పదాలు ఉన్నాయి. సమర్పించే ముందు మీ ఫిర్యాదును సవరించండి.",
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
    if worse_hits or "nunchi" in combined or "nundi" in combined:
        score += min(18, 8 * max(1, len(worse_hits)))
        factors.append(f"Time-sensitivity / worsening progression signals: {', '.join(worse_hits[:2]) or 'multi-day duration'}")
    if affected_count > 1:
        score += min(15, (affected_count - 1) * 4)
        factors.append(f"Multiple citizens/reports affected in same locality ({affected_count} linked reports)")
    if has_photo:
        score += 4
        factors.append("Visual evidence attached for faster field verification")
    if dept in ("Electricity", "Public Health", "Police and Public Safety"):
        score += 5
        factors.append(f"High-sensitivity public service department ({dept})")

    if ("streetlight" in combined or "street light" in combined or "velagatledu" in combined) and not life_hits and not worse_hits and not emergency_flag:
        score = min(score, 62.0)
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


def build_stepwise_tracking_stages(status: str, dept: str, officer: str, sla_due: str, master_id: str, affected_count: int) -> list[dict]:
    """Return detailed step-by-step processing stages showing exact progress up to the current status."""
    stage_defs = [
        (
            "Step 1: Grievance Registered & Privacy Protected",
            "Complaint logged with a unique ID, personal contact details masked in public views, and bilingual receipt generated.",
        ),
        (
            "Step 2: AI Routing, Risk Scoring & Master Incident Check",
            f"AI classified the issue under {dept} and checked area similarity (Master Incident: {master_id}, {affected_count} linked report(s)).",
        ),
        (
            "Step 3: Departmental & Officer Assignment",
            f"Routed to {dept} with nodal officer: {officer or 'Duty Nodal Officer'}. Target SLA deadline: {sla_due}.",
        ),
        (
            "Step 4: Field Inspection & Active Resolution",
            "Assigned ward/field team inspects the site, performs corrective work, and posts progress updates.",
        ),
        (
            "Step 5: Resolution Verification & Citizen Feedback",
            "Resolution proof recorded; citizen can verify outcome, download receipt, and submit a 1–5 star rating.",
        ),
    ]

    status_to_step = {
        "Submitted": 1,
        "Under Review": 2,
        "Acknowledged": 2,
        "Assigned": 3,
        "In Progress": 4,
        "Resolved": 5,
        "Closed": 5,
    }
    current_step_num = status_to_step.get(status, 1)

    stages = []
    for idx, (title, desc) in enumerate(stage_defs, 1):
        if idx < current_step_num:
            state = "completed"
            badge = "Completed"
        elif idx == current_step_num:
            state = "current"
            badge = "Completed" if status in ("Resolved", "Closed") else "Current Stage"
        else:
            state = "pending"
            badge = "Upcoming"
        stages.append({
            "step_num": idx,
            "title": title,
            "description": desc,
            "state": state,
            "badge": badge,
        })
    return stages


def _detect_chat_lang(text: str, preferred_lang: str) -> str:
    if preferred_lang and preferred_lang in SUPPORTED_LANGUAGES and preferred_lang != "en":
        return preferred_lang
    if re.search(r"[\u0C00-\u0C7F]", text or ""):
        return "te"
    return preferred_lang if preferred_lang in SUPPORTED_LANGUAGES else "en"


def answer_chatbot_doubt(question: str, lang: str = "en", audio_enabled: bool = False) -> dict:
    raw_q = (question or "").strip()
    q = raw_q.lower()
    resp_lang = _detect_chat_lang(raw_q, lang)
    lang_label, speech_locale = SUPPORTED_LANGUAGES.get(resp_lang, ("English", "en-IN"))

    if not raw_q:
        empty_en = 'Type or speak your doubt or civic problem (such as water supply, electricity, road potholes, garbage, drainage, health, education, agriculture, safety, or tracking a complaint) for a clear answer.'
        empty_te = 'మీ సందేహం లేదా సమస్యను రాయండి లేదా మాట్లాడండి (నీటి సరఫరా, కరెంట్, రోడ్డు గుంతలు, చెత్త, డ్రైనేజీ, ఆరోగ్యం, విద్య, వ్యవసాయం, భద్రత లేదా ఫిర్యాదు ట్రాకింగ్). స్పష్టమైన సమాధానం ఇస్తాను.'
        msg = empty_te if resp_lang == "te" else empty_en
        return {"reply": msg, "en": empty_en, "te": empty_te, "lang": resp_lang, "lang_label": lang_label, "speech_locale": speech_locale, "speak_audio": bool(audio_enabled), "abusive": {"flagged": False, "matched_terms": [], "highlighted_html": ""}}

    prof = detect_inappropriate_language(raw_q)
    if prof["flagged"]:
        msg = prof["warning_te"] if resp_lang == "te" else prof["warning_en"]
        return {"reply": msg, "en": prof["warning_en"], "te": prof["warning_te"], "lang": resp_lang, "lang_label": lang_label, "speech_locale": speech_locale, "speak_audio": bool(audio_enabled), "abusive": prof}
    if any(w in q for w in ['emergency', '112', '108', '100', '101', 'live wire', 'shock', 'fire', 'gas leak', 'accident', 'bleeding', 'unconscious', 'collapse', 'ambulance', 'police', 'ప్రమాదం', 'షాక్', 'మంటలు', 'కరెంట్ తీగ', 'అత్యవసర']):
        ans_en = 'Call **112** (Emergency), **108** (Ambulance), **100** (Police), or **101** (Fire) immediately for life or safety emergencies.\n• **Department:** Police and Public Safety / Electricity\n• **Action:** Keep away from the hazard first, call the helpline right away, and submit a report on **Submit Complaint** once safe.'
        ans_te = 'ప్రాణాపాయం లేదా అత్యవసర పరిస్థితి ఉంటే వెంటనే **112** (అత్యవసర సేవ), **108** (అంబులెన్స్), **100** (పోలీస్) లేదా **101** (ఫైర్) కు కాల్ చేయండి.\n• **శాఖ:** పోలీస్ మరియు ప్రజా భద్రత / విద్యుత్\n• **చర్య:** ముందుగా ప్రమాదానికి దూరంగా ఉండండి, వెంటనే హెల్ప్\u200cలైన్\u200cకు కాల్ చేయండి, సురక్షితంగా ఉన్న తర్వాత **Submit Complaint** లో నమోదు చేయండి.'
    elif any(w in q for w in ['water', 'tap', 'pipeline', 'pipe', 'water leak', 'pipe leak', 'leakage', 'tanker', 'drinking', 'contaminated', 'dirty water', 'neellu', 'neeru', 'nillu', 'నీళ్లు', 'నీరు', 'పైపు', 'లీకేజీ', 'ట్యాంకర్']):
        ans_en = 'Water supply, no water, pipe leaks, or dirty water issues are handled by **Water Supply**.\n• **How to resolve:** Open **Submit Complaint**, select your ward and **Water Supply**, state the exact water problem, attach a photo if available, and track updates via your Complaint ID in **Track Complaint**.'
        ans_te = 'నీటి సరఫరా, నీళ్లు రాకపోవడం, పైపు లీకేజీ లేదా మురికి నీటి సమస్యలను **Water Supply (నీటి సరఫరా)** శాఖ చూస్తుంది.\n• **పరిష్కార విధానం:** **Submit Complaint** తెరిచి మీ వార్డు మరియు **Water Supply** ఎంచుకోండి, సమస్యను స్పష్టంగా రాయండి (ఫోటో ఉంటే జతచేయండి), మరియు Complaint ID తో **Track Complaint** లో చూడండి.'
    elif any(w in q for w in ['electric', 'electricity', 'power', 'current', 'outage', 'powercut', 'transformer', 'streetlight', 'street light', 'voltage', 'pole', 'కరెంట్', 'విద్యుత్', 'ట్రాన్స్ఫార్మర్', 'వీధి దీప', 'లైట్']):
        ans_en = 'Power cuts, transformer faults, and street light faults are handled by **Electricity**.\n• **How to resolve:** Stay clear of damaged wires or sparking poles. Open **Submit Complaint**, select **Electricity**, mention the ward and nearest pole/landmark, and check status in **Track Complaint**.'
        ans_te = 'కరెంట్ కోతలు, ట్రాన్స్\u200cఫార్మర్ సమస్యలు మరియు వీధి దీపాల సమస్యలను **Electricity (విద్యుత్)** శాఖ చూస్తుంది.\n• **పరిష్కార విధానం:** తెగిన వైర్లు లేదా స్పార్కింగ్ ఉన్న స్తంభాలకు దూరంగా ఉండండి. **Submit Complaint** లో **Electricity** ఎంచుకుని వార్డు మరియు సమీప ల్యాండ్\u200cమార్క్ వివరాలు ఇవ్వండి.'
    elif any(w in q for w in ['road', 'pothole', 'potholes', 'bridge', 'footpath', 'traffic', 'signal', 'speed breaker', 'manhole', 'guntalu', 'రోడ్డు', 'గుంత', 'గుంతలు', 'వంతెన', 'ట్రాఫిక్']):
        ans_en = 'Potholes, damaged roads, and road hazards are handled by **Roads & Infrastructure**.\n• **How to resolve:** Open **Submit Complaint**, choose **Roads & Infrastructure**, specify the road/ward name, and attach a photo if available.'
        ans_te = 'రోడ్డు గుంతలు మరియు దెబ్బతిన్న రోడ్ల సమస్యలను **Roads & Infrastructure** శాఖ చూస్తుంది.\n• **పరిష్కార విధానం:** **Submit Complaint** లో **Roads & Infrastructure** ఎంచుకుని రోడ్డు/వార్డు పేరు రాయండి మరియు ఫోటో ఉంటే జతచేయండి.'
    elif any(w in q for w in ['garbage', 'waste', 'sanitation', 'trash', 'dump', 'sweeping', 'drain', 'drainage', 'sewage', 'gutter', 'overflow', 'clog', 'chetha', 'చెత్త', 'పారిశుద్ధ్యం', 'డ్రైనేజీ', 'మురుగు', 'కాలువ']):
        ans_en = 'Garbage collection and drainage/sewage overflow issues are handled by **Sanitation & Waste**.\n• **How to resolve:** Open **Submit Complaint**, choose **Sanitation & Waste**, mention the ward and problem details with a photo, and check ward drainage risk on **Flood & Hotspot Map**.'
        ans_te = 'చెత్త తొలగింపు మరియు డ్రైనేజీ/మురుగు సమస్యలను **Sanitation & Waste** శాఖ చూస్తుంది.\n• **పరిష్కార విధానం:** **Submit Complaint** లో **Sanitation & Waste** ఎంచుకుని వార్డు మరియు సమస్య వివరాలను ఫోటోతో పంపండి; **Flood & Hotspot Map** లో డ్రైనేజీ ప్రమాదాన్ని కూడా చూడవచ్చు.'
    elif any(w in q for w in ['health', 'hospital', 'clinic', 'doctor', 'medicine', 'dengue', 'malaria', 'fever', 'mosquito', 'fogging', 'dog', 'dogs', 'ఆసుపత్రి', 'వైద్యం', 'దోమలు', 'డెంగ్యూ', 'జ్వరం', 'కుక్కలు']):
        ans_en = 'Fogging, clinics, public health issues, and stray-dog hazards belong to **Public Health** (call **108** for medical emergencies).\n• **How to resolve:** Open **Submit Complaint**, choose **Public Health**, enter the ward/clinic details, and describe what action is needed.'
        ans_te = 'దోమల ఫాగింగ్, ఆసుపత్రి/వైద్య సమస్యలు మరియు వీధి కుక్కల సమస్యలు **Public Health (ప్రజారోగ్యం)** శాఖకు చెందుతాయి (వైద్య అత్యవసరమైతే **108** కు కాల్ చేయండి).\n• **పరిష్కార విధానం:** **Submit Complaint** లో **Public Health** ఎంచుకుని వార్డు/ఆసుపత్రి వివరాలు మరియు అవసరమైన చర్యను రాయండి.'
    elif any(w in q for w in ['education', 'school', 'college', 'teacher', 'classroom', 'midday meal', 'student', 'hostel', 'scholarship', 'పాఠశాల', 'స్కూల్', 'విద్య', 'ఉపాధ్యాయులు', 'విద్యార్థులు']):
        ans_en = 'School and education issues are handled by **Education**.\n• **How to resolve:** Open **Submit Complaint**, select **Education**, share the school name, ward, and issue, and track progress in **Track Complaint**.'
        ans_te = 'పాఠశాలలు మరియు విద్యకు సంబంధించిన సమస్యలను **Education (విద్య)** శాఖ చూస్తుంది.\n• **పరిష్కార విధానం:** **Submit Complaint** లో **Education** ఎంచుకుని పాఠశాల పేరు, వార్డు మరియు సమస్యను రాయండి.'
    elif any(w in q for w in ['agri', 'agriculture', 'farmer', 'crop', 'irrigation', 'canal', 'fertilizer', 'seed', 'borewell', 'rain damage', 'harvest', 'వ్యవసాయం', 'రైతు', 'పంట', 'సాగునీరు', 'ఎరువులు', 'విత్తనాలు']):
        ans_en = 'Crop, irrigation, and farmer issues are handled by **Agriculture & Rural Support**.\n• **How to resolve:** Open **Submit Complaint**, select **Agriculture & Rural Support**, provide the location/ward and issue details, and attach photos if helpful.'
        ans_te = 'పంటలు, సాగునీరు మరియు రైతు సమస్యలను **Agriculture & Rural Support** విభాగం చూస్తుంది.\n• **పరిష్కార విధానం:** **Submit Complaint** లో **Agriculture & Rural Support** ఎంచుకుని ప్రాంతం మరియు సమస్య వివరాలను ఫోటోతో పంపండి.'
    elif any(w in q for w in ['safety', 'crime', 'theft', 'harassment', 'nuisance', 'cctv', 'patrol', 'illegal', 'encroachment', 'noise', 'భద్రత', 'పోలీస్', 'దొంగతనం', 'వేధింపులు', 'ఆక్రమణ']):
        ans_en = 'Public safety concerns are handled under **Police and Public Safety** (call **112** or **100** immediately for active threats).\n• **How to resolve:** Submit under **Police and Public Safety** with the exact location and issue details.'
        ans_te = 'ప్రజా భద్రత సమస్యలను **Police and Public Safety** కింద నమోదు చేయవచ్చు (తక్షణ ప్రమాదమైతే వెంటనే **112** లేదా **100** కు కాల్ చేయండి).\n• **పరిష్కార విధానం:** **Submit Complaint** లో **Police and Public Safety** ఎంచుకుని ప్రాంతం మరియు సమస్య వివరాలను రాయండి.'
    elif any(w in q for w in ['track', 'status', 'receipt', 'id', 'janaseva-', 'sla', 'reopen', 'ట్రాక్', 'స్థితి', 'రసీదు', 'not showing', 'not getting']):
        ans_en = 'To track a complaint:\n1) Open **Track Complaint**.\n2) Enter your Complaint ID (such as `JANASEVA-2026-0001`) and click **Track**.\n3) View the current stage, SLA deadline, officer updates, PDF receipt, rating form, or reopen option if the issue is still unresolved.'
        ans_te = 'ఫిర్యాదు స్థితిని చూడటానికి:\n1) **Track Complaint** తెరవండి.\n2) మీ Complaint ID (ఉదాహరణకు `JANASEVA-2026-0001`) రాసి **Track** నొక్కండి.\n3) ప్రస్తుత దశ, SLA గడువు, అధికారి అప్\u200cడేట్\u200cలు, PDF రసీదు, రేటింగ్ మరియు అవసరం ఉంటే Reopen ఆప్షన్ చూడవచ్చు.'
    elif any(w in q for w in ['duplicate', 'merge', 'master', 'same issue', 'cluster', 'డూప్లికేట్', 'మాస్టర్']):
        ans_en = 'Similar complaints in the same area are linked to a **Master Incident** while keeping every individual Complaint ID active so officials can see total affected citizens and act together.'
        ans_te = 'ఒకే ప్రాంతంలోని సారూప్య ఫిర్యాదులు **Master Incident** కింద అనుసంధానించబడతాయి; ప్రతి ఫిర్యాదు ID యాక్టివ్\u200cగానే ఉంటుంది మరియు సమస్య తీవ్రత అధికారులకు స్పష్టంగా తెలుస్తుంది.'
    elif any(w in q for w in ['flood', 'rain', 'hotspot', 'map', 'వరద', 'వర్షం', 'మ్యాప్']):
        ans_en = '**Flood & Hotspot Map** shows ward complaint clusters and estimates flood risk (0–100) using rainfall and drainage sliders.'
        ans_te = '**Flood & Hotspot Map** వార్డుల వారీ ఫిర్యాదులు మరియు వర్షపాతం/డ్రైనేజీ స్లైడర్ల ఆధారంగా 0–100 వరద ముప్పు స్కోరును చూపిస్తుంది.'
    else:
        ans_en = "Regarding your question (" + raw_q + "): please share the civic issue or feature you need help with (such as water, electricity, roads, sanitation, health, education, agriculture, safety, or tracking ID JANASEVA-2026-0001) so I can give a direct answer."
        ans_te = "మీ ప్రశ్న (" + raw_q + ") గురించి: మీకు ఏ సమస్య లేదా ఫీచర్ గురించి సహాయం కావాలో స్పష్టంగా చెప్పండి (నీళ్లు, కరెంట్, రోడ్లు, చెత్త/డ్రైనేజీ, ఆరోగ్యం, విద్య, వ్యవసాయం, భద్రత లేదా ఫిర్యాదు ట్రాకింగ్). నేను నేరుగా సమాధానం ఇస్తాను."

    chosen_text = ans_te if resp_lang == "te" else ans_en
    return {"reply": chosen_text, "en": ans_en, "te": ans_te, "lang": resp_lang, "lang_label": lang_label, "speech_locale": speech_locale, "speak_audio": bool(audio_enabled), "abusive": prof}

    has_ward = bool(re.search(r"(ward|kallur|nandyal|budhawarapeta|joharapuram|ashok|orvakal|colony|street|road|వీధి|వార్డు|కాలనీ)", q))

    if any(w in q for w in [
        "emergency", "112", "108", "100", "101", "live wire", "shock", "fire", "gas leak",
        "accident", "bleeding", "unconscious", "collapse", "ambulance", "police",
        "ప్రమాదం", "షాక్", "మంటలు", "కరెంట్ తీగ", "అత్యవసర"
    ]):
        ans_en = (
            "🚨 **Emergency Guidance (Detailed):** If life, fire, or medical safety is in danger, call **112** (National Emergency), "
            "**108** (Ambulance), **100** (Police), or **101** (Fire) immediately—do not wait for online portal processing.\n"
            "• **Suggested Department:** Electricity / Police and Public Safety\n"
            "• **Step-by-Step Action:** 1) Move people and children away from hazards. 2) Call 112/108/100 immediately. "
            "3) Once safe, submit a complaint on JanaSeva with the Urgent/Emergency box checked so it is flagged CRITICAL."
        )
        ans_te = (
            "🚨 **అత్యవసర మార్గదర్శకం (వివరాలు):** ప్రాణాపాయం, మంటలు లేదా వైద్య అత్యవసర పరిస్థితి ఉంటే వెంటనే **112** (అత్యవసర సేవ), "
            "**108** (అంబులెన్స్), **100** (పోలీస్) లేదా **101** (ఫైర్) కు కాల్ చేయండి.\n"
            "• **సూచించిన శాఖ:** విద్యుత్ / పోలీస్ మరియు ప్రజా భద్రత\n"
            "• **దశల వారీ చర్యలు:** 1) ప్రమాద ప్రాంతానికి దూరంగా ఉండండి. 2) వెంటనే 112/108/100 కు కాల్ చేయండి. "
            "3) సురక్షితంగా ఉన్న తర్వాత జనసేవలో అత్యవసర ఫిర్యాదు నమోదు చేయండి."
        )

    elif any(w in q for w in [
        "water", "tap", "pipeline", "pipe", "water leak", "pipe leak", "leakage", "tanker", "drinking", "contaminated", "dirty water",
        "neellu", "neeru", "nillu", "నీళ్లు", "నీరు", "పైపు", "లీకేజీ", "ట్యాంకర్"
    ]):
        follow_en = "" if has_ward else "\n• **Follow-up Question:** Which ward or street is affected, and how many days has this water issue continued?"
        follow_te = "" if has_ward else "\n• **తదుపరి ప్రశ్న:** ఏ వార్డు లేదా వీధిలో ఈ సమస్య ఉంది మరియు ఎన్ని రోజులుగా కొనసాగుతోంది?"
        ans_en = (
            "💧 **Water Supply Guidance (Detailed):**\n"
            "• **Suggested Department:** Water Supply\n"
            "• **Step-by-Step Solution:** 1) Open **Submit Complaint**, select your Ward/Area, and choose **Water Supply**. "
            "2) Clearly describe whether there is no water supply, low pressure, a burst pipeline, or dirty/contaminated water, and attach a photo/video. "
            "3) Copy your `JANASEVA-...` Complaint ID and track updates under **Track Complaint**." + follow_en
        )
        ans_te = (
            "💧 **నీటి సరఫరా మార్గదర్శకం (వివరాలు):**\n"
            "• **సూచించిన శాఖ:** నీటి సరఫరా (Water Supply)\n"
            "• **దశల వారీ పరిష్కారం:** 1) **Submit Complaint** తెరిచి మీ వార్డు మరియు **Water Supply** శాఖను ఎంచుకోండి. "
            "2) నీళ్లు రావడం లేదా, పైపు లీకేజీ ఉందా లేదా కలుషిత నీరు వస్తుందా అనేది స్పష్టంగా రాసి ఫోటో జతచేయండి. "
            "3) మీ Complaint ID తో **Track Complaint** లో ఎప్పటికప్పుడు స్థితిని పరిశీలించండి." + follow_te
        )

    elif any(w in q for w in [
        "electric", "electricity", "power", "current", "outage", "powercut", "transformer", "streetlight", "street light", "voltage", "pole",
        "కరెంట్", "విద్యుత్", "ట్రాన్స్ఫార్మర్", "వీధి దీప", "లైట్"
    ]):
        follow_en = "" if has_ward else "\n• **Follow-up Question:** Which ward or landmark is affected, and is this a power outage, transformer fault, or streetlight issue?"
        follow_te = "" if has_ward else "\n• **తదుపరి ప్రశ్న:** ఏ వార్డు లేదా ల్యాండ్‌మార్క్ వద్ద సమస్య ఉంది? ఇది కరెంట్ కోతా, ట్రాన్స్‌ఫార్మర్ సమస్య లేదా వీధి దీపాల సమస్యా?"
        ans_en = (
            "⚡ **Electricity & Streetlight Guidance (Detailed):**\n"
            "• **Suggested Department:** Electricity\n"
            "• **Step-by-Step Solution:** 1) Stay clear of any hanging or sparking wires (call **112** if life safety is threatened). "
            "2) Open **Submit Complaint**, select **Electricity**, and mention the nearest pole/transformer/landmark. "
            "3) Track field assignment and restoration progress using your Complaint ID." + follow_en
        )
        ans_te = (
            "⚡ **విద్యుత్ మరియు వీధి దీపాల మార్గదర్శకం (వివరాలు):**\n"
            "• **సూచించిన శాఖ:** విద్యుత్ (Electricity)\n"
            "• **దశల వారీ పరిష్కారం:** 1) తెగిన లేదా స్పార్కింగ్ ఉన్న తీగలకు దూరంగా ఉండండి (ప్రమాదమైతే **112** కు కాల్ చేయండి). "
            "2) **Submit Complaint** లో **Electricity** ఎంచుకుని సమీప స్తంభం/ట్రాన్స్‌ఫార్మర్/ల్యాండ్‌మార్క్ వివరాలు ఇవ్వండి. "
            "3) మీ Complaint ID ద్వారా మరమ్మత్తు స్థితిని ట్రాక్ చేయండి." + follow_te
        )

    elif any(w in q for w in [
        "road", "pothole", "potholes", "bridge", "footpath", "traffic", "signal", "speed breaker", "manhole",
        "guntalu", "రోడ్డు", "గుంత", "గుంతలు", "వంతెన", "ట్రాఫిక్"
    ]):
        follow_en = "" if has_ward else "\n• **Follow-up Question:** Which road stretch or ward has potholes or damage, and is it causing accidents or traffic jams?"
        follow_te = "" if has_ward else "\n• **తదుపరి ప్రశ్న:** ఏ రోడ్డు లేదా వార్డులో గుంతలు/నష్టం ఉంది మరియు దీనివల్ల ట్రాఫిక్ లేదా ప్రమాద ముప్పు ఉందా?"
        ans_en = (
            "🛣️ **Roads & Infrastructure Guidance (Detailed):**\n"
            "• **Suggested Department:** Roads & Infrastructure\n"
            "• **Step-by-Step Solution:** 1) Open **Submit Complaint** and choose **Roads & Infrastructure**. "
            "2) Provide the exact street/junction name and attach a photo of the pothole, damaged road, or open manhole. "
            "3) Multiple reports on the same stretch link into a shared Master Incident while keeping each citizen's ID trackable." + follow_en
        )
        ans_te = (
            "🛣️ **రహదారులు మరియు మౌలిక సదుపాయాల మార్గదర్శకం (వివరాలు):**\n"
            "• **సూచించిన శాఖ:** రహదారులు మరియు మౌలిక సదుపాయాలు (Roads & Infrastructure)\n"
            "• **దశల వారీ పరిష్కారం:** 1) **Submit Complaint** లో **Roads & Infrastructure** ఎంచుకోండి. "
            "2) రోడ్డు/జంక్షన్ పేరు మరియు గుంతలు లేదా దెబ్బతిన్న రోడ్డు ఫోటో జతచేయండి. "
            "3) ఒకే ప్రాంతంలోని ఫిర్యాదులు Master Incident కింద కలిసి వేగంగా పరిష్కరించబడతాయి." + follow_te
        )

    elif any(w in q for w in [
        "garbage", "waste", "sanitation", "trash", "dump", "sweeping", "drain", "drainage", "sewage", "gutter", "overflow", "clog",
        "chetha", "చెత్త", "పారిశుద్ధ్యం", "డ్రైనేజీ", "మురుగు", "కాలువ"
    ]):
        follow_en = "" if has_ward else "\n• **Follow-up Question:** Which ward/street needs garbage clearance or drain desilting, and is sewage overflowing onto the road?"
        follow_te = "" if has_ward else "\n• **తదుపరి ప్రశ్న:** ఏ వార్డు/వీధిలో చెత్త తొలగింపు లేదా డ్రైనేజీ శుభ్రత అవసరం? మురుగు నీరు రోడ్డుపైకి పొంగుతోందా?"
        ans_en = (
            "♻️ **Sanitation & Drainage Guidance (Detailed):**\n"
            "• **Suggested Department:** Sanitation & Waste\n"
            "• **Step-by-Step Solution:** 1) Open **Submit Complaint** and select **Sanitation & Waste**. "
            "2) Specify uncollected waste, blocked drains, or sewage overflow with ward details and photo evidence. "
            "3) Check ward waterlogging risk and preventive drain tasks on the **Flood & Hotspot Map**." + follow_en
        )
        ans_te = (
            "♻️ **పారిశుద్ధ్యం మరియు డ్రైనేజీ మార్గదర్శకం (వివరాలు):**\n"
            "• **సూచించిన శాఖ:** పారిశుద్ధ్యం మరియు వ్యర్థాల నిర్వహణ (Sanitation & Waste)\n"
            "• **దశల వారీ పరిష్కారం:** 1) **Submit Complaint** లో **Sanitation & Waste** ఎంచుకోండి. "
            "2) చెత్త తొలగింపు లేదా డ్రైనేజీ పొంగిపొర్లడం గురించి వార్డు వివరాలతో ఫోటో జతచేయండి. "
            "3) **Flood & Hotspot Map** లో డ్రైనేజీ ప్రమాద స్థితిని కూడా చూడవచ్చు." + follow_te
        )

    elif any(w in q for w in [
        "health", "hospital", "clinic", "doctor", "medicine", "dengue", "malaria", "fever", "mosquito", "fogging", "dog", "dogs",
        "ఆసుపత్రి", "వైద్యం", "దోమలు", "డెంగ్యూ", "జ్వరం", "కుక్కలు"
    ]):
        follow_en = "" if has_ward else "\n• **Follow-up Question:** Which ward or health facility is affected, and do you need fogging, medical support, or stray animal action?"
        follow_te = "" if has_ward else "\n• **తదుపరి ప్రశ్న:** ఏ వార్డు లేదా ఆసుపత్రిలో సమస్య ఉంది? ఫాగింగ్, వైద్య సేవలు లేదా వీధి కుక్కల నియంత్రణ అవసరమా?"
        ans_en = (
            "🏥 **Public Health Guidance (Detailed):**\n"
            "• **Suggested Department:** Public Health\n"
            "• **Step-by-Step Solution:** 1) Call **108** immediately for medical emergencies. "
            "2) Submit a grievance under **Public Health** for mosquito breeding/fogging, fever/dengue alerts, clinic/medicine issues, or stray dog hazards. "
            "3) Health-related reports receive higher risk priority." + follow_en
        )
        ans_te = (
            "🏥 **ప్రజారోగ్య మార్గదర్శకం (వివరాలు):**\n"
            "• **సూచించిన శాఖ:** ప్రజారోగ్యం (Public Health)\n"
            "• **దశల వారీ పరిష్కారం:** 1) అత్యవసర వైద్య సహాయం కోసం వెంటనే **108** కు కాల్ చేయండి. "
            "2) దోమల ఫాగింగ్, జ్వరాలు, ఆసుపత్రి సమస్యలు లేదా వీధి కుక్కల కోసం **Public Health** కింద ఫిర్యాదు చేయండి." + follow_te
        )

    elif any(w in q for w in [
        "education", "school", "college", "teacher", "classroom", "midday meal", "student", "hostel", "scholarship",
        "పాఠశాల", "స్కూల్", "విద్య", "ఉపాధ్యాయులు", "విద్యార్థులు"
    ]):
        follow_en = "" if has_ward else "\n• **Follow-up Question:** Which school/college or ward is affected, and is the issue related to infrastructure, sanitation, or staff?"
        follow_te = "" if has_ward else "\n• **తదుపరి ప్రశ్న:** ఏ పాఠశాల/కళాశాల లేదా వార్డులో సమస్య ఉంది? ఇది వసతులు, పారిశుద్ధ్యం లేదా సిబ్బంది గురించా?"
        ans_en = (
            "🎓 **Education Support Guidance (Detailed):**\n"
            "• **Suggested Department:** Education\n"
            "• **Step-by-Step Solution:** 1) Open **Submit Complaint** and select **Education**. "
            "2) Share the institution name, ward, and exact issue (classrooms, drinking water/toilets, safety, or staff). "
            "3) Track inspection updates via your Complaint ID." + follow_en
        )
        ans_te = (
            "🎓 **విద్య మరియు పాఠశాలల మార్గదర్శకం (వివరాలు):**\n"
            "• **సూచించిన శాఖ:** విద్య (Education)\n"
            "• **దశల వారీ పరిష్కారం:** 1) **Submit Complaint** లో **Education** ఎంచుకోండి. "
            "2) పాఠశాల/కళాశాల పేరు, వార్డు మరియు సమస్య వివరాలను నమోదు చేయండి. "
            "3) మీ Complaint ID తో పురోగతిని ట్రాక్ చేయండి." + follow_te
        )

    elif any(w in q for w in [
        "agri", "agriculture", "farmer", "crop", "irrigation", "canal", "fertilizer", "seed", "borewell", "rain damage", "harvest",
        "వ్యవసాయం", "రైతు", "పంట", "సాగునీరు", "ఎరువులు", "విత్తనాలు"
    ]):
        follow_en = "" if has_ward else "\n• **Follow-up Question:** Which village or ward is affected, and does this involve irrigation water, crop damage, or fertilizer/seed supply?"
        follow_te = "" if has_ward else "\n• **తదుపరి ప్రశ్న:** ఏ గ్రామం లేదా వార్డులో సమస్య ఉంది? ఇది సాగునీరు, పంట నష్టం లేదా ఎరువులు/విత్తనాల గురించా?"
        ans_en = (
            "🌾 **Agriculture & Farmer Guidance (Detailed):**\n"
            "• **Suggested Department:** Agriculture & Rural Support\n"
            "• **Step-by-Step Solution:** 1) Open **Submit Complaint** and select **Agriculture & Rural Support**. "
            "2) Describe the crop, canal/irrigation, or input supply issue with location details and attach photos. "
            "3) Download your bilingual receipt and track follow-up status." + follow_en
        )
        ans_te = (
            "🌾 **వ్యవసాయం మరియు రైతు మార్గదర్శకం (వివరాలు):**\n"
            "• **సూచించిన శాఖ:** వ్యవసాయం మరియు గ్రామీణ సహాయం (Agriculture & Rural Support)\n"
            "• **దశల వారీ పరిష్కారం:** 1) **Submit Complaint** లో **Agriculture & Rural Support** ఎంచుకోండి. "
            "2) పంట నష్టం, సాగునీటి కాలువ లేదా ఎరువుల సమస్యను వివరించి ఫోటో జతచేయండి. "
            "3) రసీదు డౌన్‌లోడ్ చేసుకుని స్థితిని ట్రాక్ చేయండి." + follow_te
        )

    elif any(w in q for w in [
        "safety", "crime", "theft", "harassment", "nuisance", "cctv", "patrol", "illegal", "encroachment", "noise",
        "భద్రత", "పోలీస్", "దొంగతనం", "వేధింపులు", "ఆక్రమణ"
    ]):
        follow_en = "" if has_ward else "\n• **Follow-up Question:** Where is this happening, and is immediate police help needed?"
        follow_te = "" if has_ward else "\n• **తదుపరి ప్రశ్న:** ఈ సమస్య ఎక్కడ జరుగుతోంది? తక్షణ పోలీస్ సహాయం అవసరమా?"
        ans_en = (
            "🛡️ **Public Safety Guidance (Detailed):**\n"
            "• **Suggested Department:** Police and Public Safety\n"
            "• **Step-by-Step Solution:** 1) Call **112** or **100** immediately for active threats or emergencies (**181** Women Helpline, **1098** Child Helpline). "
            "2) For civic safety concerns, public nuisance, or encroachment, submit under **Police and Public Safety**. "
            "3) Personal contact numbers remain masked on public views." + follow_en
        )
        ans_te = (
            "🛡️ **ప్రజా భద్రత మార్గదర్శకం (వివరాలు):**\n"
            "• **సూచించిన శాఖ:** పోలీస్ మరియు ప్రజా భద్రత (Police & Public Safety)\n"
            "• **దశల వారీ పరిష్కారం:** 1) తక్షణ ప్రమాదం ఉంటే **112** లేదా **100** (**181** మహిళల సహాయం, **1098** పిల్లల సహాయం) కు కాల్ చేయండి. "
            "2) సాధారణ భద్రత లేదా ఆక్రమణ సమస్యల కోసం **Police and Public Safety** కింద ఫిర్యాదు చేయండి." + follow_te
        )

    elif any(w in q for w in ["track", "status", "receipt", "id", "janaseva-", "sla", "ట్రాక్", "స్థితి", "రసీదు", "not showing", "not getting"]):
        ans_en = (
            "🔍 **Detailed Step-by-Step Complaint Tracking:**\n"
            "• **Step 1:** Open **Track Complaint** from the top navigation bar.\n"
            "• **Step 2:** Enter your exact Complaint ID (such as `JANASEVA-2026-0001`) and click **Track**.\n"
            "• **Step 3:** Review the step-by-step progress stages (Registration → AI Routing & Master Incident Check → Officer Assignment → Field Inspection → Resolution), SLA deadline, officer updates, and download your receipt."
        )
        ans_te = (
            "🔍 **దశల వారీ ఫిర్యాదు ట్రాకింగ్ వివరాలు:**\n"
            "• **దశ 1:** పై మెనూలో **Track Complaint** ను తెరవండి.\n"
            "• **దశ 2:** మీ Complaint ID (ఉదాహరణకు `JANASEVA-2026-0001`) నమోదు చేసి **Track** పై క్లిక్ చేయండి.\n"
            "• **దశ 3:** ఫిర్యాదు ఏ దశ వరకు ప్రాసెస్ అయింది, SLA గడువు మరియు అధికారి అప్‌డేట్‌లను స్పష్టంగా చూడవచ్చు."
        )

    elif any(w in q for w in ["duplicate", "merge", "master", "same issue", "cluster", "డూప్లికేట్", "మాస్టర్"]):
        ans_en = (
            "🔗 **Master Incident & Duplicate Grouping:**\n"
            "• Similar complaints in the same area are linked into one **Master Incident** so officials see total affected citizens, while every individual Complaint ID stays active and trackable."
        )
        ans_te = (
            "🔗 **మాస్టర్ ఇన్సిడెంట్ అనుసంధానం:**\n"
            "• ఒకే ప్రాంతంలోని సారూప్య ఫిర్యాదులు **Master Incident** కు అనుసంధానించబడతాయి; ప్రతి ఫిర్యాదు ID భద్రంగా ఉంటుంది."
        )

    elif any(w in q for w in ["flood", "rain", "hotspot", "map", "వరద", "వర్షం", "మ్యాప్"]):
        ans_en = (
            "🌧️ **FloodGuard AI & Hotspot Map:**\n"
            "• Open **Flood & Hotspot Map** to inspect ward clusters and adjust rainfall and drainage sliders to view 0–100 flood risk scores and preventive drain tasks."
        )
        ans_te = (
            "🌧️ **ఫ్లడ్‌గార్డ్ AI & హాట్‌స్పాట్ మ్యాప్:**\n"
            "• **Flood & Hotspot Map** లో వార్డుల వారీ ఫిర్యాదులు మరియు వర్షపాతం/డ్రైనేజీ ఆధారంగా 0–100 వరద ముప్పు స్కోరు చూడవచ్చు."
        )

    else:
        ans_en = (
            "👋 **How can I clarify your doubt in detail?**\n"
            "I can help with **Water Supply, Electricity, Roads & Infrastructure, Sanitation & Waste, Drainage, Public Health, Education, Agriculture, Public Safety, Municipal Administration, or Complaint Tracking**.\n"
            "• **Follow-up Question:** What specific problem are you facing, and which ward or area is it in? Share those details so I can give you exact steps and the right department."
        )
        ans_te = (
            "👋 **మీ సందేహాన్ని నేను వివరంగా ఎలా స్పష్టం చేయగలను?**\n"
            "నేను **నీటి సరఫరా, విద్యుత్, రహదారులు, పారిశుద్ధ్యం & డ్రైనేజీ, ప్రజారోగ్యం, విద్య, వ్యవసాయం, ప్రజా భద్రత, మున్సిపల్ సేవలు మరియు ఫిర్యాదు ట్రాకింగ్** గురించి వివరంగా సహాయపడగలను.\n"
            "• **తదుపరి ప్రశ్న:** మీ సమస్య ఏమిటి మరియు ఏ వార్డు/ప్రాంతంలో ఉంది? వివరాలు చెబితే సరైన శాఖ మరియు పరిష్కార దశలు అందిస్తాను."
        )

    chosen_text = ans_te if resp_lang == "te" else ans_en
    return {
        "reply": chosen_text,
        "en": ans_en,
        "te": ans_te,
        "lang": resp_lang,
        "lang_label": lang_label,
        "speech_locale": speech_locale,
        "speak_audio": bool(audio_enabled),
        "abusive": prof,
    }
