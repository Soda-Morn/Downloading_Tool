# GoodShort DL

A desktop app to download DramaBox drama episodes from [dramaboxdb.com](https://www.dramaboxdb.com).

## Requirements

- Python 3.9+
- Pillow is optional — without it the poster image won't load, everything else works fine

## Setup

```bash
# 1. Create a virtual environment (recommended)
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run
python main.py
```

## Usage

1. Paste a DramaBox URL (series or single episode) into the URL bar and click **Fetch**
2. Tick the episodes you want (or use **Free Only** to auto-select unlocked ones)
3. Choose a save folder if needed
4. Click **Download Selected**

## Paid episodes (cookies)

1. Log in to dramaboxdb.com in Chrome or Firefox
2. Install the **"Get cookies.txt LOCALLY"** browser extension
3. Export cookies and save the file as `cookies.txt` in this folder
4. Re-run the app — paid episodes you own will be unlocked

## Project structure

```
.
├── src/
│   └── dramabox/
│       ├── __init__.py
│       ├── ui.py           # Tkinter dark UI
│       └── downloader.py   # Download backend
├── tests/
├── downloads/              # Default save location (created on first download)
├── cookies.txt             # (optional) your dramaboxdb.com session cookies
├── main.py                 # Entry point — run this
├── requirements.txt
├── pyproject.toml
└── .gitignore
```
