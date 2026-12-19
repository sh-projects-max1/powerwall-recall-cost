#!/usr/bin/env python3
"""Save your Powerwall's 5-minute energy history to one CSV file.

EXPERIMENTAL. This uses Tesla's unofficial owner API, which Tesla may change or
switch off at any time. Part of Powerwall Recall Cost (MIT licence). Not
affiliated with or endorsed by Tesla.

How it works: it opens Tesla's own sign-in page in your browser. You sign in
THERE (your password is never typed into this script). Tesla then sends you to a
"Page not found" page: copy that page's address and paste it here. The script
keeps the sign-in only in memory, never writes it to disk and never prints it.
It then asks Tesla for each day's history and writes
tesla-history-<from>-<to>.csv, which the Powerwall Recall Cost web page reads.

Needs Python 3.9 or newer and nothing else (on Windows also: py -m pip install tzdata).
"""

import base64
import csv
import hashlib
import json
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import date, datetime, timedelta

AUTH = "https://auth.tesla.com/oauth2/v3"
CALLBACK = "https://auth.tesla.com/void/callback"
API = "https://owner-api.teslamotors.com/api/1"
HEADER = ["timestamp", "home_kwh", "solar_kwh", "grid_import_kwh", "grid_export_kwh",
          "battery_out_kwh", "battery_in_kwh"]
UA = "powerwall-recall-cost-helper"


# ---- pure parts (tested without a network) --------------------------------------------------------

def make_pkce():
    """(verifier, S256 challenge) as in RFC 7636."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorize_url(challenge, state):
    query = urllib.parse.urlencode({
        "client_id": "ownerapi", "code_challenge": challenge, "code_challenge_method": "S256",
        "redirect_uri": CALLBACK, "response_type": "code", "scope": "openid email offline_access",
        "state": state,
    }, quote_via=urllib.parse.quote)
    return f"{AUTH}/authorize?{query}"


def parse_callback(url, state):
    """The code from the address of the 'Page not found' page; checks the state we sent."""
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url.strip()).query)
    if query.get("state", [None])[0] != state:
        raise ValueError("That address is not from this sign-in (the check code does not match). Start again.")
    if "code" not in query:
        raise ValueError("That address has no sign-in code in it. Copy the whole address of the 'Page not found' page.")
    return query["code"][0]


def end_date_param(day, tz):
    """The last second of local day `day`, ISO 8601 with the site's UTC offset."""
    return datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=tz).isoformat()


def _wh(entry, *names):
    return sum(float(entry.get(n) or 0) for n in names) / 1000.0


def map_row(entry, tz):
    """One Tesla time_series entry (Wh) -> (local datetime, [home, solar, import, export, batt_out, batt_in] in kWh)."""
    when = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).astimezone(tz)
    return when, [
        _wh(entry, "consumer_energy_imported_from_grid", "consumer_energy_imported_from_solar",
            "consumer_energy_imported_from_battery"),
        _wh(entry, "solar_energy_exported"),
        _wh(entry, "grid_energy_imported"),
        _wh(entry, "grid_energy_exported_from_solar", "grid_energy_exported_from_battery"),
        _wh(entry, "battery_energy_exported"),
        _wh(entry, "battery_energy_imported_from_grid", "battery_energy_imported_from_solar"),
    ]


def day_rows(series, day, tz):
    """Only the rows of local day `day`, de-duplicated by time, in time order. Tesla sometimes sends more days."""
    rows = {}
    for entry in series or []:
        when, values = map_row(entry, tz)
        if when.date() == day:
            rows[when] = values
    return sorted(rows.items())


def write_csv(path, rows):
    """rows: [(local datetime, values)] in time order."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        for when, values in rows:
            w.writerow([when.isoformat()] + [f"{v:.4f}" for v in values])


# ---- talking to Tesla ------------------------------------------------------------------------------

class TeslaError(Exception):
    pass


def request(url, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Content-Type": "application/json"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        explain = {401: "Tesla did not accept the sign-in (it may have expired). Run the script again.",
                   403: "Tesla refused the request. The unofficial API may have changed.",
                   404: "Tesla does not know that address. The unofficial API may have changed.",
                   429: "Tesla says too many requests. Wait a few minutes and run the script again."}
        raise TeslaError(explain.get(e.code, f"Tesla answered with error {e.code}.")) from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise TeslaError(f"Could not reach Tesla ({getattr(e, 'reason', e)}). Check the internet connection.") from None


def sign_in():
    verifier, challenge = make_pkce()
    state = secrets.token_urlsafe(16)
    url = authorize_url(challenge, state)
    print("\nYour browser will open Tesla's sign-in page. Sign in there.")
    print("Afterwards Tesla shows a 'Page not found' page. That is expected.")
    print("Copy the address of that page (from the address bar) and paste it here.\n")
    if not webbrowser.open(url):
        print("Could not open the browser. Open this address yourself:\n" + url + "\n")
    while True:
        try:
            code = parse_callback(input("Pasted address: "), state)
            break
        except ValueError as e:
            print(e)
    token = request(f"{AUTH}/token", body={
        "grant_type": "authorization_code", "client_id": "ownerapi", "code": code,
        "code_verifier": verifier, "redirect_uri": CALLBACK})
    return token["access_token"]


def ask_date(prompt, default):
    while True:
        text = input(f"{prompt} [{default.isoformat()}]: ").strip()
        if not text:
            return default
        try:
            return date.fromisoformat(text)
        except ValueError:
            print("Please type a date like 2026-12-18.")


def main():
    print(__doc__.split("\n\n")[0] + "\n(experimental: Tesla may stop this working)\n")
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        sys.exit("This needs Python 3.9 or newer.")
    token = sign_in()
    sites = [p for p in request(f"{API}/products", token)["response"] if p.get("energy_site_id")]
    if not sites:
        sys.exit("No Powerwall or energy site found on that Tesla account.")
    site = sites[0]
    if len(sites) > 1:
        for i, s in enumerate(sites, 1):
            print(f"  {i}. {s.get('site_name') or s['energy_site_id']}")
        site = sites[int(input("Which site? (number): ")) - 1]
    sid = site["energy_site_id"]
    tzname = request(f"{API}/energy_sites/{sid}/site_info", token)["response"]["installation_time_zone"]
    try:
        tz = ZoneInfo(tzname)
    except Exception:
        sys.exit(f"Python cannot find the time zone {tzname}. On Windows run: py -m pip install tzdata   then try again.")
    fault = ask_date("Date your Powerwall went out of service", datetime.now(tz).date())
    start = ask_date("First day to save", fault - timedelta(days=14))
    end = ask_date("Last day to save", datetime.now(tz).date())

    rows, day = [], start
    try:
        while day <= end:
            query = urllib.parse.urlencode({"kind": "energy", "period": "day", "time_zone": tzname,
                                            "end_date": end_date_param(day, tz)})
            series = request(f"{API}/energy_sites/{sid}/calendar_history?{query}", token)["response"].get("time_series")
            got = day_rows(series, day, tz)
            rows += got
            print(f"{day}: {len(got)} readings")
            day += timedelta(days=1)
            time.sleep(1)
    except TeslaError as e:
        print(f"\nStopped at {day}: {e}\nKeeping what was fetched so far.")
    if not rows:
        sys.exit("Nothing was fetched, so no file was written.")
    name = f"tesla-history-{start.isoformat()}-{rows[-1][0].date().isoformat()}.csv"
    write_csv(name, rows)
    print(f"\nSaved {len(rows)} readings to {name}. Drop that file on the Powerwall Recall Cost page.")


if __name__ == "__main__":
    main()
