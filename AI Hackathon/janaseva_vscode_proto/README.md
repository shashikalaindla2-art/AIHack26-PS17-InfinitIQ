# Janaseva — VS Code website prototype

A responsive civic grievance intelligence dashboard inspired by the PS-17 brief. It demonstrates:
- English, Telugu and Telugu-English complaint entry
- Rule-based demo department/category and urgency suggestions
- Grouping a new report into an existing Master Incident when the department and area match
- Individual complaint IDs retained and linked to the Master Incident
- Citizen complaint tracking and a shared progress timeline
- Officer status updates propagated to linked complaints
- Department overview, SLA visual, area insights and CSV report export
- Public dashboard views show aggregate/issue data, not citizen contact details

## Run in VS Code

1. Extract `janaseva-vscode.zip`.
2. Open the `janaseva-vscode` folder in VS Code.
3. Install the **Live Server** extension (Ritwick Dey).
4. Right-click `index.html` → **Open with Live Server**.

You can also open `index.html` directly in a modern browser, but Live Server is recommended.

## Demo interactions

- Click **Register complaint** and submit a complaint. Try:
  - `No water supply in our street since yesterday`
  - `మా వీధిలో నీళ్లు రావడం లేదు`
  - `Garbage has not been collected for four days`
- Use the same area and similar issue to see the report linked to an existing Master Incident.
- Open **Track a complaint** and use the newly generated complaint ID.
- Open **Officer workspace** and update an incident status to see linked complaint tracking change.
- Use **Area insights → Download weekly report** to export a CSV.

Seed demo complaint ID: `JS-2026-1042`

## Important prototype limitations

This is a front-end demonstration. Data is stored in the browser's `localStorage` on the current device. AI classification and duplicate grouping are simple keyword/area rules, not a trained ML model. The dashboard's starting metrics are illustrative. ETA values are indicative demo estimates, not government commitments. There is no real government department integration, authentication, server database, SMS/email delivery, or live multi-user synchronization.

## Recommended next implementation stage

Connect a backend (FastAPI or Node/Express) with PostgreSQL, authentication and role-based access. Replace keyword routing with a multilingual classifier; use sentence embeddings plus area/time/category signals for duplicate suggestions, with human review for uncertain matches. Add server-side audit logs, official SLA configuration, notification service and privacy controls before any real deployment.
