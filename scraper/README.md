# YouTube Zero-API Scraper Backend

This is the FastAPI-based web scraper backend. It parses YouTube's public web pages directly, extracting structured channel metadata and real-time video metrics. 

By leveraging dynamic JSON parsing of YouTube's `ytInitialData` payload, it completely bypasses official YouTube Data API quota restrictions.

## 🚀 Setup & Run

### 1. Install Dependencies
Make sure you have Python 3.10+ installed.

```bash
pip install -r requirements.txt
```

### 2. Start the Scraper Server
Run the FastAPI application with Uvicorn:

```bash
uvicorn youtube_scraper:app --host 127.0.0.1 --port 8080 --reload
```

The service will start at `http://127.0.0.1:8080`. You can access the interactive API docs at `http://127.0.0.1:8080/docs`.

---

## 🛠️ Adaptive Proxy Configuration (Optional)

To scale scraping and prevent IP rate-limiting under heavy usage, create a `.env` file in this directory and define a proxy connection string:

```ini
PROXY_URL=http://username:password@proxy_host:proxy_port
```

* **No PROXY_URL (Moderate Mode)**: Routes requests directly through your home/office connection (ideal for light daily use).
* **PROXY_URL Set (Heavy Mode)**: Automatically routes all YouTube requests through your rotating proxy service for high-volume analytics.
