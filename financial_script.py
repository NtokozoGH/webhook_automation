
import os
import sqlite3
import smtplib
import logging
import requests
import yfinance as yf

from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from urllib.parse import quote
from xml.etree import ElementTree as ET


# ==========================================
# JSE TOP 40 MONITOR CONFIGURATION
# ==========================================

THRESHOLD = 5.0

# Initial top 10 by estimated index weighting.
# Update these following quarterly index reviews.

COMPANIES = {
    "GFI.JO": "Gold Fields",
    "NPN.JO": "Naspers",
    "ANG.JO": "AngloGold Ashanti",
    "FSR.JO": "FirstRand",
    "CPI.JO": "Capitec",
    "MTN.JO": "MTN Group",
    "SBK.JO": "Standard Bank",
    "VAL.JO": "Valterra Platinum",
    "AGL.JO": "Anglo American",
    "ABG.JO": "Absa Group"
}

DATABASE = "jse_alerts.db"

# Email configuration: set these as environment variables
EMAIL_ADDRESS = os.getenv("23ntokozon@gmail.com")
EMAIL_PASSWORD = os.getenv("Stocktrack")
RECEIVER_EMAIL = os.getenv("23ntokozon@gmail.com")


# ==========================================
# LOGGING
# ==========================================

logging.basicConfig(
    filename="jse_monitor.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


# ==========================================
# DATABASE - PREVENT REPEATED ALERTS
# ==========================================

def initialise_database():

    connection = sqlite3.connect(DATABASE)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            ticker TEXT,
            alert_date TEXT,
            PRIMARY KEY (ticker, alert_date)
        )
    """)

    connection.commit()
    connection.close()


def already_alerted(ticker):

    connection = sqlite3.connect(DATABASE)

    today = datetime.now().strftime("%Y-%m-%d")

    result = connection.execute(
        "SELECT 1 FROM alerts WHERE ticker=? AND alert_date=?",
        (ticker, today)
    ).fetchone()

    connection.close()

    return result is not None


def save_alert(ticker):

    connection = sqlite3.connect(DATABASE)

    today = datetime.now().strftime("%Y-%m-%d")

    connection.execute(
        "INSERT OR IGNORE INTO alerts VALUES (?, ?)",
        (ticker, today)
    )

    connection.commit()
    connection.close()


# ==========================================
# GET SHARE PRICE DATA
# ==========================================

def get_share_data(ticker):

    try:
        stock = yf.Ticker(ticker)

        history = stock.history(
            period="5d",
            interval="1d",
            auto_adjust=False
        )

        history = history.dropna(subset=["Close"])

        if len(history) < 2:
            logging.warning(f"Insufficient price data: {ticker}")
            return None

        previous_close = float(history["Close"].iloc[-2])
        latest_close = float(history["Close"].iloc[-1])

        percentage_change = (
            (latest_close - previous_close)
            / previous_close
        ) * 100

        return {
            "previous_close": previous_close,
            "latest_close": latest_close,
            "change": percentage_change,
            "date": str(history.index[-1].date())
        }

    except Exception as error:

        logging.error(f"Price error for {ticker}: {error}")
        return None


# ==========================================
# GET COMPANY NEWS
# ==========================================

def get_company_news(company):

    try:

        query = quote(f"{company} South Africa shares stock")

        url = (
            "https://news.google.com/rss/search?q="
            + query
            + "&hl=en-ZA&gl=ZA&ceid=ZA:en"
        )

        response = requests.get(
            url,
            timeout=15,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        response.raise_for_status()

        root = ET.fromstring(response.content)

        headlines = []

        for item in root.findall(".//item")[:5]:

            title = item.findtext("title")
            link = item.findtext("link")

            if title and link:
                headlines.append(f"{title}\n{link}")

        return headlines if headlines else [
            "No recent headlines found."
        ]

    except Exception as error:

        logging.error(f"News error for {company}: {error}")

        return ["Unable to retrieve company news."]


# ==========================================
# EMAIL NOTIFICATION
# ==========================================

def send_email(alerts):

    if not all([
        EMAIL_ADDRESS,
        EMAIL_PASSWORD,
        RECEIVER_EMAIL
    ]):

        print("\nEmail not configured. Showing alerts below.")
        return

    subject = "JSE ALERT: Share movement exceeds 5%"

    body = """
JSE TOP 40 INVESTMENT MONITOR

WARNING: One or more monitored shares have
moved beyond your 5% threshold.

These movements require further investigation.

"""

    for alert in alerts:

        body += f"""
----------------------------------------
COMPANY: {alert['company']}
JSE CODE: {alert['ticker']}

Previous Close: R{alert['previous_close']:.2f}
Latest Close: R{alert['latest_close']:.2f}

Daily Movement: {alert['change']:.2f}%
Trading Date: {alert['date']}

NEWS HEADLINES:
"""

        for headline in alert["news"]:
            body += f"\n{headline}\n"

    body += """

IMPORTANT:
This is a risk-monitoring notification.
It is not an automatic buy or sell instruction.

Investigate the underlying cause before making
any investment decision.
"""

    message = MIMEMultipart()

    message["From"] = EMAIL_ADDRESS
    message["To"] = RECEIVER_EMAIL
    message["Subject"] = subject

    message.attach(MIMEText(body, "plain"))

    try:

        with smtplib.SMTP("smtp.gmail.com", 587) as server:

            server.starttls()

            server.login(
                EMAIL_ADDRESS,
                EMAIL_PASSWORD
            )

            server.send_message(message)

        print("Email notification sent successfully.")

    except Exception as error:

        logging.error(f"Email error: {error}")
        print("Email could not be sent:", error)


# ==========================================
# MAIN MONITORING FUNCTION
# ==========================================

def run_monitor():

    initialise_database()

    print("\n===================================")
    print("      JSE TOP 40 MONITOR")
    print("===================================")

    alerts = []

    for ticker, company in COMPANIES.items():

        print(f"\nChecking {company} ({ticker})...")

        data = get_share_data(ticker)

        if data is None:
            print("Price data unavailable.")
            continue

        change = data["change"]

        print(
            f"Previous Close: R{data['previous_close']:.2f}"
        )

        print(
            f"Latest Close: R{data['latest_close']:.2f}"
        )

        print(f"Daily Change: {change:.2f}%")

        # Check whether movement exceeds 5%
        if abs(change) > THRESHOLD:

            print("\n*** ALERT: THRESHOLD EXCEEDED ***")

            if already_alerted(ticker):
                print("Alert already sent today.")
                continue

            print("Investigating company news...")

            news = get_company_news(company)

            alert = {
                "company": company,
                "ticker": ticker,
                "previous_close": data["previous_close"],
                "latest_close": data["latest_close"],
                "change": change,
                "date": data["date"],
                "news": news
            }

            alerts.append(alert)

            save_alert(ticker)

    # Send one consolidated email
    if alerts:

        print("\n===================================")
        print("         RISK ALERTS")
        print("===================================")

        for alert in alerts:

            print(
                f"\n{alert['company']}: "
                f"{alert['change']:.2f}%"
            )

            for headline in alert["news"]:
                print(headline)

        send_email(alerts)

    else:

        print("\nNo new alerts triggered.")

    print("\nMonitoring completed.")


# ==========================================
# RUN PROGRAM
# ==========================================

if __name__ == "__main__":

    run_monitor()

