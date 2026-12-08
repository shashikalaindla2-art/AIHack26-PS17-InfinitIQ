import os
import random
import pandas as pd

SEED = 42

TEMPLATES = [
    ("Water Supply", "Pipe Leakage", "Water pipeline burst near {ward}, clean neellu wasting on road since morning.", 72),
    ("Water Supply", "No Water Supply", "Ma {ward} lo 3 days nundi drinking neellu ravatledu, please send water tanker.", 78),
    ("Water Supply", "Contaminated Water", "Tap lo dirty smell water vastundi in {ward}, children getting stomach infection.", 88),
    ("Water Supply", "Pipe Leakage", "{ward} ప్రధాన రహదారి వద్ద నీటి పైపు లీకేజీ అవుతోంది, వెంటనే మరమ్మత్తు చేయండి.", 74),
    ("Electricity", "Live Wire Hazard", "Broken electric wire hanging low on road at {ward}, high shock danger for kids!", 96),
    ("Electricity", "Power Outage", "Frequent current powercut in {ward} every night for 5 hours, transformer sparking.", 82),
    ("Electricity", "Streetlight Fault", "Streetlights not working near {ward} bus stop, very dark and unsafe at night.", 65),
    ("Electricity", "Power Outage", "{ward} కాలనీలో రాత్రి నుండి కరెంట్ లేదు, ట్రాన్స్ఫార్మర్ సమస్య పరిష్కరించండి.", 80),
    ("Sanitation & Waste", "Drainage Overflow", "Open drainage gutter overflowing in {ward}, foul smell and mosquito breeding.", 84),
    ("Sanitation & Waste", "Garbage Collection", "Chetha garbage dump not cleared for 1 week near {ward} market junction.", 68),
    ("Sanitation & Waste", "Drainage Overflow", "Rain water mixed with sewage entering houses in {ward}, urgent health risk.", 89),
    ("Sanitation & Waste", "Garbage Collection", "{ward} వీధిలో చెత్త కుప్పలు పేరుకుపోయాయి, మున్సిపల్ సిబ్బందిని పంపండి.", 66),
    ("Roads & Infrastructure", "Potholes & Damage", "Deep road guntalu potholes near {ward} school causing bike accidents daily.", 85),
    ("Roads & Infrastructure", "Manhole Open", "Open manhole without cover on main road at {ward}, immediate accident hazard.", 94),
    ("Roads & Infrastructure", "Traffic Signal Fault", "Traffic signal lights dead at {ward} circle causing heavy jam.", 62),
    ("Roads & Infrastructure", "Potholes & Damage", "{ward} రోడ్డుపై పెద్ద గుంతలు పడ్డాయి, వాహనదారులకు ప్రమాదకరంగా ఉంది.", 81),
    ("Public Health", "Vector / Dengue Outbreak", "Multiple dengue fever cases reported in {ward}, need fogging and medical camp.", 92),
    ("Public Health", "Stray Animal Menace", "Aggressive stray dogs biting pedestrians near {ward} park.", 79),
    ("Public Health", "Clinic Staffing", "PHC clinic in {ward} lacks doctor and emergency medicines today.", 86),
    ("Public Health", "Vector / Dengue Outbreak", "{ward} ప్రాంతంలో దోమలు విపరీతంగా పెరిగాయి, ఫాగింగ్ చేయించండి.", 83),
]

WARDS = [
    ("Ward 1 - Kallur", 15.8120, 78.0320),
    ("Ward 4 - Nandyal Checkpost", 15.8225, 78.0480),
    ("Ward 7 - Budhawarapeta", 15.8310, 78.0375),
    ("Ward 11 - Joharapuram", 15.8045, 78.0550),
    ("Ward 15 - Ashok Nagar", 15.8280, 78.0260),
    ("Ward 19 - Orvakal Road", 15.7950, 78.0680),
]

NOISE_SUFFIXES = [
    "",
    " pls take action fast.",
    " Call me at 9876543210 for location.",
    " Urgent sir!!",
    " Already complained twice, no response.",
]


def generate_dataset(n_samples: int = 600, out_path: str = "data/grievances_dataset.csv") -> pd.DataFrame:
    rng = random.Random(SEED)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    rows = []
    for idx in range(1, n_samples + 1):
        dept, subcat, tmpl, base_urg = rng.choice(TEMPLATES)
        ward_name, lat, lon = rng.choice(WARDS)
        suffix = rng.choice(NOISE_SUFFIXES)
        text = tmpl.format(ward=ward_name) + suffix
        urgency = max(25, min(99, base_urg + rng.randint(-6, 5)))
        sla_hours = 6 if urgency >= 85 else (24 if urgency >= 70 else 48)
        status = rng.choices(["Resolved", "In Progress", "Overdue"], weights=[0.55, 0.30, 0.15])[0]
        sim_resolution_hrs = round(sla_hours * rng.uniform(0.45, 1.35), 1)
        rows.append(
            {
                "complaint_id": f"GRV-2026-{idx:04d}",
                "ward": ward_name,
                "lat": round(lat + rng.uniform(-0.004, 0.004), 5),
                "lon": round(lon + rng.uniform(-0.004, 0.004), 5),
                "complaint_text": text,
                "department": dept,
                "sub_category": subcat,
                "urgency_score": urgency,
                "sla_hours": sla_hours,
                "status": status,
                "simulated_resolution_hours": sim_resolution_hrs,
            }
        )
    df = pd.DataFrame(rows)
    df.to_csv(out_path, index=False)
    return df


if __name__ == "__main__":
    df = generate_dataset()
    print(f"Generated {len(df)} records -> data/grievances_dataset.csv")
