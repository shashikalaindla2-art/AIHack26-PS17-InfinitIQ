# JanaSeva — Smart Citizen Grievance, Master Incident & FloodGuard AI System
## AI Internal Hackathon 2026 · PS-17: Citizen Grievance Classification & Smart Routing

**Theme:** Theme 5 — Public Services, Agri & Sustainability  
**Team Name:** InfinitIQ (`RC-02`)  
**College:** Ravindra College of Engineering for Women (RCEW), Kurnool  

### Team Members
1. **Indla Venkata Shashikala** (Team Leader) — `243TA05326` | 3rd Year CSE
2. **Kuruva Susmitha** — `233TA05143` | 3rd Year CSE
3. **Rupineni Madhupooja** — `253TA31178` | 2nd Year CAI
4. **Penabadi Manisree** — `253TA31172` | 2nd Year CAI
5. **Kurdi Shivani** — `253TA31155` | 2nd Year CAI-C
6. **N. Sree Sahithya** — `253TA31039` | 2nd Year CAI-C

---

### Core Features Included
- **JanaSeva AI Assistant:** Bilingual (English & Telugu) doubt-clearing chatbot with browser Web Speech API voice input and audio summary readout.
- **Citizen Portal & Role-Based Auth (`/submit`, `/login`, `/register`, `/my`):** Optional PII (masked in public views), photo/video upload with preview, live speech-to-text, inappropriate language warning check, emergency flag, and downloadable PDF receipt (`/receipt/<id>`).
- **AI Classification, Explainability & Urgency Scoring:** TF-IDF + Logistic Regression classifier with key-phrase explanations and 0–100 urgency scoring (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`).
- **Master Incident & Duplicate Grouping:** TF-IDF cosine similarity links similar complaints in the same area to a Master Incident while preserving individual complaint IDs and counting affected citizens.
- **Live Tracking & SLA Escalation (`/track`):** Timestamped status timeline, overdue flags, officer progress, and post-resolution citizen ratings & feedback.
- **FloodGuard AI & Hotspot Map (`/map`):** Interactive Leaflet + OpenStreetMap visualization with rainfall/drainage risk scoring (0–100), priority alerts, and preventive maintenance tracking.
- **AI Analytics & Weekly Reports (`/analytics`, `/reports`):** Customer satisfaction scores, area-wise charts, department performance, CSV & PDF exports.
- **Admin Dashboard (`/admin`):** Secure login, complaint filtering, AI department override, officer assignment, duplicate review, and public notice publishing.
- **Included Prototypes:** Original Streamlit app (`app/streamlit_app.py`) and VS Code static prototype (`janaseva_vscode_proto/`).

### Setup & Run Instructions (CPU Laptop)
```bash
pip install -r requirements.txt
copy .env.example .env
python app.py --hash Admin@123
# Paste the generated hash into .env as ADMIN_PASSWORD_HASH=...
python app.py
# Open http://127.0.0.1:5000
```
