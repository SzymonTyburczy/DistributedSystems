import asyncio
import os
import statistics
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
import httpx
from fastapi import FastAPI, Form, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, model_validator

app = FastAPI(title="Company Metrics Service", version="1.0.0")
APP_API_KEY = os.getenv("APP_API_KEY", "tajne_haslo")

EXCHANGE_TICKERS = {
    "nasdaq": ["AAPL", "MSFT", "NVDA"],
    "nyse": ["IBM", "KO", "GE"],
    "wse": ["KGH.WA", "PKN.WA", "CDR.WA"],
}

class ReportRequest(BaseModel):
    exchange: str = Field(..., description="nasdaq, nyse, or wse")
    tickers: List[str]
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    last_n_days: Optional[int] = None

    @model_validator(mode="after")
    def validate_dates(self) -> "ReportRequest":
        if self.last_n_days:
            self.end_date = date.today()
            self.start_date = self.end_date - timedelta(days=self.last_n_days - 1)
        if not self.start_date or not self.end_date:
            raise ValueError("Podaj zakres dat (start/end) LUB ostatnie N dni (last_n_days)")
        if self.start_date > self.end_date:
            raise ValueError("Data początkowa nie może być po końcowej")
        self.tickers = [t.strip().upper() for t in self.tickers[:5] if t.strip()]
        return self

async def fetch_yahoo(client: httpx.AsyncClient, url: str, params: dict) -> dict:
    try:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return {}

async def fetch_stooq(client: httpx.AsyncClient, ticker: str, ex: str, start: date, end: date) -> dict:
    suffix = ".pl" if ex.lower() == "wse" else ".us"
    params = {"s": f"{ticker.lower()}{suffix}", "i": "d", "d1": start.strftime("%Y%m%d"), "d2": end.strftime("%Y%m%d")}
    try:
        resp = await client.get("https://stooq.pl/q/d/l/", params=params)
        resp.raise_for_status()
        data = {}
        for line in resp.text.strip().splitlines()[1:]:
            parts = line.split(",")
            if len(parts) >= 5:
                data[date.fromisoformat(parts[0])] = float(parts[4])
        return data
    except Exception:
        return {}

def process_prices(prices: dict) -> dict:
    if not prices: return {"avg": "Brak", "min": "Brak", "max": "Brak", "trend": "Brak danych"}
    closes = list(prices.values())
    returns = [(c - p) / p * 100 for p, c in zip(closes[:-1], closes[1:]) if p != 0]
    
    return {
        "avg": round(statistics.mean(closes), 2),
        "min": round(min(closes), 2),
        "max": round(max(closes), 2),
        "change_pct": round((closes[-1] - closes[0]) / closes[0] * 100, 2) if closes[0] != 0 else 0,
        "volatility_pct": round(statistics.stdev(returns), 2) if len(returns) > 1 else 0,
        "trend": "Wzrostowy" if closes[-1] > closes[0] else "Spadkowy"
    }

def generate_svg(prices: dict, w=400, h=150) -> str:
    if len(prices) < 2: return "<span>Brak danych do wykresu</span>"
    closes = list(prices.values())
    min_v, max_v = min(closes), max(closes)
    span = max_v - min_v or 1.0
    pts = " ".join(f"{i*(w/(len(closes)-1))},{h - ((c-min_v)/span*h)}" for i, c in enumerate(closes))
    return f'<svg width="{w}" height="{h}" style="border:1px solid #ccc; background:#f9f9f9;"><polyline fill="none" stroke="#1f4b99" stroke-width="2" points="{pts}"/></svg>'

async def build_report(req: ReportRequest):
    async with httpx.AsyncClient(timeout=15) as client:
        results = []
        for ticker in req.tickers:
            ts1 = int(datetime.combine(req.start_date, datetime.min.time(), timezone.utc).timestamp())
            ts2 = int(datetime.combine(req.end_date, datetime.min.time(), timezone.utc).timestamp())
            
            y_quote_t = fetch_yahoo(client, "https://query1.finance.yahoo.com/v7/finance/quote", {"symbols": ticker})
            y_chart_t = fetch_yahoo(client, f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}", {"period1": ts1, "period2": ts2, "interval": "1d"})
            s_data_t = fetch_stooq(client, ticker, req.exchange, req.start_date, req.end_date)
            
            y_quote, y_chart, s_prices = await asyncio.gather(y_quote_t, y_chart_t, s_data_t)

            y_prices = {}
            try:
                res = y_chart["chart"]["result"][0]
                for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]):
                    if c is not None: y_prices[datetime.fromtimestamp(t, tz=timezone.utc).date()] = c
            except (KeyError, IndexError, TypeError): pass

            pe_ratio = y_quote.get("quoteResponse", {}).get("result", [{}])[0].get("trailingPE", "Brak")

            results.append({
                "ticker": ticker,
                "pe_ratio": pe_ratio,
                "yahoo_stats": process_prices(y_prices),
                "stooq_stats": process_prices(s_prices),
                "yahoo_svg": generate_svg(y_prices),
                "stooq_svg": generate_svg(s_prices)
            })
        return {"exchange": req.exchange, "start": req.start_date, "end": req.end_date, "data": results}

def verify_key(key: str):
    if key != APP_API_KEY: raise HTTPException(401, "Błędny klucz API")

@app.get("/", response_class=HTMLResponse)
async def index():
    opts = "".join(f'<option value="{k}">{k.upper()}</option>' for k in EXCHANGE_TICKERS.keys())
    hints = "".join(f"<li><b>{k.upper()}</b>: {', '.join(v)}</li>" for k, v in EXCHANGE_TICKERS.items())
    
    return f"""
    <html><body style="font-family: Arial, sans-serif; max-width: 800px; margin: auto; padding: 20px;">
        <h1>Giełda - Raport Finansowy</h1>
        <div style="background: #f0f0f0; padding: 15px; border-radius: 8px; margin-bottom: 20px;">
            <h3>Podpowiedzi tickerów:</h3><ul>{hints}</ul>
        </div>
        <form method="post" action="/report">
            <p>Giełda: <select name="exchange">{opts}</select></p>
            <p>Tickery (po przecinku): <input type="text" name="tickers" required placeholder="np. AAPL, MSFT" style="width: 300px;"></p>
            <fieldset><legend>Okres czasu (wybierz jedno)</legend>
                <p>Data od: <input type="date" name="start_date"> Data do: <input type="date" name="end_date"></p>
                <p>LUB Ostatnie N dni: <input type="number" name="last_n_days" placeholder="np. 30"></p>
            </fieldset>
            <p>Klucz API: <input type="text" name="api_key" value="tajne_haslo"></p>
            <button type="submit" style="padding: 10px 20px; font-size: 16px; cursor: pointer;">Generuj Raport</button>
        </form>
    </body></html>
    """

@app.post("/report", response_class=HTMLResponse)
async def html_report(
    exchange: str = Form(...), tickers: str = Form(...), 
    start_date: Optional[date] = Form(None), end_date: Optional[date] = Form(None), 
    last_n_days: Optional[int] = Form(None), api_key: str = Form(...)
):
    try:
        verify_key(api_key)
        req = ReportRequest(exchange=exchange, tickers=tickers.split(","), start_date=start_date, end_date=end_date, last_n_days=last_n_days)
        report = await build_report(req)
    except Exception as e:
        return f"<html><body style='font-family: Arial;'><h2>Błąd: {e}</h2><a href='/'>Powrót</a></body></html>"

    html = f"<html><body style='font-family: Arial, sans-serif; max-width: 900px; margin: auto; padding: 20px;'>"
    html += f"<h1>Raport ({report['start']} do {report['end']})</h1><a href='/'>&larr; Powrót</a><hr>"
    for item in report["data"]:
        html += f"""
        <h2>{item['ticker']} (P/E Ratio: {item['pe_ratio']})</h2>
        <div style="display:flex; gap: 40px; margin-bottom: 30px;">
            <div>
                <h3 style="color: #1f4b99;">Yahoo Finance</h3>
                <p>Średnia: <b>{item['yahoo_stats']['avg']}</b> | Min: {item['yahoo_stats']['min']} | Max: {item['yahoo_stats']['max']}</p>
                <p>Zmiana: {item['yahoo_stats'].get('change_pct', 0)}% | Trend: <b>{item['yahoo_stats']['trend']}</b></p>
                {item['yahoo_svg']}
            </div>
            <div>
                <h3 style="color: #1f4b99;">Stooq</h3>
                <p>Średnia: <b>{item['stooq_stats']['avg']}</b> | Min: {item['stooq_stats']['min']} | Max: {item['stooq_stats']['max']}</p>
                <p>Zmiana: {item['stooq_stats'].get('change_pct', 0)}% | Trend: <b>{item['stooq_stats']['trend']}</b></p>
                {item['stooq_svg']}
            </div>
        </div><hr>"""
    return html + "</body></html>"

@app.get("/api/report")
async def api_report(exchange: str, tickers: str, start_date: Optional[date] = None, end_date: Optional[date] = None, last_n_days: Optional[int] = None, x_api_key: str = Header(None)):
    verify_key(x_api_key)
    req = ReportRequest(exchange=exchange, tickers=tickers.split(","), start_date=start_date, end_date=end_date, last_n_days=last_n_days)
    return await build_report(req)