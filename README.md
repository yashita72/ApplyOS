# ApplyOS

ApplyOS is an open-source job application workspace that brings your career profile, application tracking, AI-assisted writing, outreach, and browser-based form filling into one place.

[![Live Demo](https://img.shields.io/badge/Live%20Demo-ApplyOS-2563EB?logo=vercel&logoColor=white)](https://apply-os-black.vercel.app)
![MIT License](https://img.shields.io/badge/License-MIT-blue.svg)
![Next.js](https://img.shields.io/badge/Next.js-15-black?logo=next.js)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi)
![Gemini AI](https://img.shields.io/badge/Gemini%20AI-Google-4285F4?logo=googlegemini)

## Features

- **Profile Vault** — Keep contact details, experience, education, skills, and reusable application answers in one profile.
- **AI Resume & Cover Letter Studio** — Tailor resume content, generate cover letters, and export application documents as PDFs. Gemini is optional; local template fallbacks keep the workflows usable without an API key.
- **Cold Email & Gmail OAuth Sync** — Draft outreach emails, review them before sending, send through Gmail, and sync job-related messages.
- **Chrome Extension Auto-Filler** — Fill supported application form fields from your Profile Vault, draft answers to screening questions, and save job details to your tracker.
- **Verification Queue** — Review generated outreach drafts before sending.
- **Application Tracker & Analytics** — Track application stages and see pipeline summaries.
- **Conversational Job Hunter** — Search public and curated job leads by role, skills, location, and work mode, then launch resume and outreach workflows from each match.

## Technology

| Area | Technologies |
| --- | --- |
| Frontend | Next.js 15, React 19, TypeScript, Tailwind CSS |
| API | Python 3.12+, FastAPI, Pydantic |
| Data and cache | SQLite for local development; PostgreSQL and Redis in Docker Compose |
| AI and documents | Google Gemini API, ReportLab PDF generation |
| Email integration | Google OAuth 2.0 and Gmail API |
| Browser integration | Chrome Extension Manifest V3 |

## Architecture

```mermaid
flowchart LR
    Browser[Next.js web app] -->|HTTP API| API[FastAPI backend]
    Extension[Chrome extension] -->|Profile and autofill API| API
    API --> DB[(SQLite or PostgreSQL)]
    API --> Cache[(Redis, optional locally)]
    API --> Gemini[Gemini API, optional]
    API --> Gmail[Gmail API via Google OAuth]
```

The backend exposes its interactive API documentation at `http://localhost:8000/docs`. The browser app and the extension communicate with the backend over the local API.

## Local setup

### Prerequisites

- Python 3.12 or newer
- Node.js and npm
- Google Chrome (to load the extension)
- Optional: a Gemini API key for live AI generation
- Optional: a Serper API key (`SEARCH_API_KEY`) for public LinkedIn hiring-post discovery
- Optional: a Google Cloud OAuth client for Gmail features

### 1. Configure environment variables

From the repository root, copy the example file and edit the values you need:

```powershell
Copy-Item .env.example .env
```

At minimum, local defaults use SQLite and the API URLs shown below. To use live Gemini generation, set `GEMINI_API_KEY`. Without it, AI workflows use template or profile-based fallbacks.
To enable public LinkedIn hiring-post discovery, set `SEARCH_API_KEY` to a Serper API key. ApplyOS searches indexed public post URLs through Serper and does not scrape LinkedIn directly. Without a key or when the search provider is unavailable, the homepage returns matching saved leads from the database.

Next.js reads environment files from the frontend directory, so create `frontend\.env.local` with:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Do not commit `.env` or `frontend\.env.local`; both contain local configuration and are ignored by Git.

### 2. Configure Google Cloud OAuth for Gmail (optional)

1. In Google Cloud Console, create or select a project and enable the Gmail API.
2. Configure the OAuth consent screen and add your Google account as a test user if the app is in testing mode.
3. Create an OAuth client ID for a **Web application**.
4. Add this exact authorized redirect URI:
   `http://localhost:8000/api/outreach/gmail/callback`
5. Copy the client ID and secret into `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. Keep `GOOGLE_REDIRECT_URI` set to the same callback URL.

Restart the backend after changing environment settings. Gmail connection and synchronization require this OAuth configuration.

### 3. Start the backend

From the repository root, create a virtual environment and install the backend dependencies:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Start the API from the repository root so it reads the root `.env` file:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Check `http://localhost:8000/health` or open `http://localhost:8000/docs`.

The job feed can be refreshed from the Job Hunter page or directly through the API:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/jobs/ingest `
  -ContentType "application/json" -Body '{"refresh_source":true}'
```

The endpoint imports the public Arbeitnow feed when available and reports source errors without blocking imports. To add a curated lead manually, post JSON to `/jobs/manual` with `title`, `company`, and optional fields such as `location`, `work_mode`, `role_type`, `skills_tags`, `apply_url`, `description`, and `recruiter_email`. Bulk curated leads can be included as a `leads` array in `/jobs/ingest`. Browse/filter leads with `GET /jobs`; the conversational endpoint is `POST /chat/jobs`.

Run the backend tests from a second terminal:

```powershell
backend\.venv\Scripts\python.exe -m pytest -v backend
```

### 4. Start the frontend

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The homepage (`/`) guides you through role, location, and resume preferences before searching public hiring posts. The app also includes Job Leads at `/hunt`, the application tracker at `/tracker`, Profile Vault, Studio, Outreach & Gmail, and extension setup pages.

To verify a production build:

```powershell
npm run build
```

### 5. Load the unpacked Chrome extension

1. Start the backend and frontend.
2. Open `chrome://extensions` in Chrome and enable **Developer mode**.
3. Select **Load unpacked** and choose the repository's `extension` folder.
4. Pin ApplyOS, open its popup, and sync your profile.
5. Visit a job application page and use the extension to fill supported fields or save the page to your tracker.

## Screenshots

| Dashboard | Job Tracker |
| --- | --- |
| ![ApplyOS dashboard with application metrics and pipeline](./Screenshots/ss1.PNG "Dashboard")<br>**Dashboard.** Review application metrics, hiring stages, and quick actions. | ![Job tracker with application statuses and ATS match scores](./Screenshots/ss2.PNG "Job Tracker")<br>**Job Tracker.** Search applications, update hiring stages, and launch resume tailoring. |

| AI Resume Studio | Outreach & Gmail |
| --- | --- |
| ![AI Resume and Cover Letter Studio with tailored resume preview](./Screenshots/ss3.PNG "AI Resume Studio")<br>**AI Resume Studio.** Tailor resume content, review match keywords, and prepare PDF exports. | ![Outreach verification queue and Gmail integration](./Screenshots/ss4.PNG "Outreach and Gmail")<br>**Outreach & Gmail.** Verify cold email drafts and connect Gmail for sending and sync. |

| Profile Vault | Chrome Extension |
| --- | --- |
| ![Profile Vault with personal and contact details](./Screenshots/ss5.PNG "Profile Vault")<br>**Profile Vault.** Manage the profile information used for resume tailoring and form autofill. | ![Chrome Extension setup and live autofill payload preview](./Screenshots/ss6.PNG "Chrome Extension")<br>**Chrome Extension.** Set up the Manifest V3 extension and inspect its autofill payload. |

## Roadmap and good first issues

Contributions are welcome. Good first issues include:

- Improve Workday and Lever form selectors in the Chrome extension.
- Add DOCX resume export.
- Add a dark mode toggle.
- Expand the automated test coverage for API and extension workflows.
- Improve setup documentation and accessibility.

See [CONTRIBUTING.md](CONTRIBUTING.md) for development and pull request guidance. Please report bugs and propose features with the templates in `.github/ISSUE_TEMPLATE/`.

## License

ApplyOS is released under the [MIT License](LICENSE).
