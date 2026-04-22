---
name: web-fetch
description: Fetch and read the text content of a URL. Use when Steve needs to visit a research source, read a 360Brew reference article, or check a LinkedIn intelligence URL. Trigger words: fetch URL, read article, visit link, browse page, get content from.
---

## How to Fetch a URL

Use Python to fetch and extract readable text from any URL:

```python
import httpx
from bs4 import BeautifulSoup

def fetch_url(url: str) -> str:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; Steve-InspritVision-Bot/1.0)"}
    r = httpx.get(url, headers=headers, timeout=15, follow_redirects=True)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)[:8000]
```

Use this to read articles from 360BREW_RESEARCH_PAPER.md sources.
Always summarise findings back into the knowledge base context for the current run.
Never store fetched content permanently — use only within the active pipeline run.
