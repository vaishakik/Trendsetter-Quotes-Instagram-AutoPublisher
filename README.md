# Trendsetter Instagram Autopublisher

A standalone commercial-ready app to:
- Auto-generate quote/story carousel posts
- Auto-create images
- Auto-publish to Instagram using Meta Graph API
- Schedule posting via UI or terminal

This folder is fully self-contained and can be pushed as its own GitHub repo.

---

## App Name

Product name used in UI/docs:
**Trendsetter Instagram Autopublisher**

---

## 1) Quick Start

From inside this folder:

```bash
cd trendsetter_quotes_autopublisher
# Recommended: Python 3.11+ (Python 3.9 is EOL and may trigger Google/urllib3 warnings on macOS).
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set keys in `.env`, then run:

```bash
streamlit run app.py
```

---

## Fixing Common Python/SSL Warnings (macOS)

If you see warnings about:
- Python 3.9 being unsupported/EOL (Google libraries)
- `urllib3 v2 only supports OpenSSL 1.1.1+` but your Python is using LibreSSL

Use a newer Python that is built with OpenSSL (recommended: Python 3.11+ via python.org installer or Homebrew),
then recreate the venv and reinstall deps:

```bash
rm -rf .venv
python3.11 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
```

This project uses the newer Gemini SDK `google-genai`. If you previously installed the deprecated one, remove it:

```bash
pip uninstall -y google-generativeai
pip install -U google-genai
```

## 2) Configuration Options

You can configure via:
- Streamlit UI (`app.py`)
- `.env` file
- CLI (`cli.py`)

Notes:
- `data/settings.json` is created/updated by the UI and stores secrets. It is intentionally gitignored.
- Use `data/settings.example.json` as a reference template (do not put real keys in the repo).

### Validate config

```bash
python cli.py validate
```

### Show current config (masked)

```bash
python cli.py config-show
```

### Set one value

```bash
python cli.py config-set quote_context "startup burnout and focus"
python cli.py config-set slides_count 6
```

---

## 3) Run Commands

### Generate assets only

```bash
python cli.py generate --topic "self doubt"
```

### Generate + post now

```bash
python cli.py post-now --topic "career struggles"
```

### Schedule runner (daemon)

```bash
python cli.py schedule-run --times 09:00,15:00,21:00 --topic ""
```

Use empty `--topic` to fall back to configured `QUOTE_CONTEXT` (or random if context is also empty).

---

## 4) Required API Keys and Setup

## A) Gemini API Key

1. Open: `https://aistudio.google.com/`
2. Create API key
3. Put it in `GEMINI_API_KEY`

## B) Instagram Graph API Setup (Meta/Facebook)

Official docs:
- `https://developers.facebook.com/docs/instagram-platform/`
- `https://developers.facebook.com/docs/instagram-platform/content-publishing/`

### Steps

1. Create Meta app in `https://developers.facebook.com/`
2. Convert Instagram account to Professional (Business/Creator)
3. Link IG account to a Facebook Page
4. Request permissions:
- `instagram_basic`
- `instagram_content_publish`
- `pages_show_list`
- `pages_read_engagement`
- `business_management` (often needed)

5. Generate short-lived user token (Graph API Explorer)

6. Exchange for long-lived user token:

```text
GET https://graph.facebook.com/v22.0/oauth/access_token
  ?grant_type=fb_exchange_token
  &client_id={APP_ID}
  &client_secret={APP_SECRET}
  &fb_exchange_token={SHORT_LIVED_USER_TOKEN}
```

7. Get Page token:

```text
GET https://graph.facebook.com/v22.0/me/accounts?access_token={LONG_LIVED_USER_TOKEN}
```

Use page `access_token` as:
- `INSTAGRAM_ACCESS_TOKEN`

8. Get Instagram Business Account ID:

```text
GET https://graph.facebook.com/v22.0/{PAGE_ID}?fields=instagram_business_account&access_token={PAGE_TOKEN}
```

Use resulting IG id as:
- `INSTAGRAM_BUSINESS_ACCOUNT_ID`

Important:
- Dev mode only works for app roles/testers
- Public/commercial rollout usually requires app review + Live mode

## C) Public Image Hosting (Required by Graph API)

Graph API needs public image URLs. Choose one:
- `PUBLIC_IMAGE_BASE_URL` (your CDN/server)
- Cloudinary (recommended)

### Cloudinary quick setup

1. Create account: `https://cloudinary.com/`
2. Get cloud name
3. Create **unsigned upload preset**
4. Set:
- `CLOUDINARY_CLOUD_NAME`
- `CLOUDINARY_UPLOAD_PRESET`

---

## 5) UI Notes

`app.py` provides:
- secure key input form
- one-click generate
- one-click generate + post
- session-based scheduler controls

For persistent scheduler on VPS/server, use CLI `schedule-run` under `systemd`/`supervisor`.

---

## 6) Folder Structure

- `app.py` - Streamlit app
- `cli.py` - terminal commands
- `settings_manager.py` - settings persistence/validation
- `scheduler_service.py` - scheduled jobs
- `runner.py` - launches local `main.py`/`create_post.py`
- `main.py` - full automation pipeline
- `create_post.py` - generation-only pipeline
- `gemini_content_generator.py` - content generation
- `image_processor.py` - slide rendering
- `instagram_api.py` - Graph API posting
- `audio_processor.py` - audio generation
- `database_manager.py` - duplicate checks and history
- `fonts/`, `templates/` - required assets

---

## 7) Security Checklist

- Do not commit `.env`
- Do not commit `data/settings.json`
- Rotate keys if leaked
- Use server secret manager for production
- Keep `REQUIRE_UPLOAD_APPROVAL=False` for unattended posting
