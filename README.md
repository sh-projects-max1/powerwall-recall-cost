# Powerwall Recall Cost

[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=000)](https://buymeacoffee.com/shanehughei)

Tesla is recalling some Powerwall 2 batteries in Australia. While a recalled
battery is switched off waiting for replacement, your house buys more power from
the grid than it otherwise would. Tesla says it will consider reimbursing lost
savings case by case.

This Home Assistant integration works out **what the missing battery is costing you**
and writes a **report (PDF and CSV)** you can email to Tesla.

> Not affiliated with or endorsed by Tesla. The figure is an estimate, not an invoice.

## What you need

- Home Assistant with the **Energy dashboard** set up (Settings → Dashboards → Energy):
  - your **grid** with a **price** for the power you buy (a fixed price, or a price sensor);
  - your **battery** (Powerwall charge and discharge);
  - solar is optional.
- [HACS](https://hacs.xyz) installed.

Nothing else to wire up: prices, solar and battery figures all come from the Energy dashboard.

## Install

1. In HACS, open the three-dot menu → **Custom repositories**.
2. Add `https://github.com/sh-projects-max1/powerwall-recall-cost`, type **Integration**.
3. Download **Powerwall Recall Cost** and restart Home Assistant.
4. Settings → Devices & services → **Add integration** → *Powerwall Recall Cost*.

## The setup form

| Question | What to put |
|---|---|
| Name | Leave as is |
| Powerwall 2 units at the site | How many you had before the recall |
| Units recalled | How many are recalled (shown in the report only) |
| Taken out of service | The date in your Tesla app notice |
| Backup reserve | The backup reserve in your Tesla app (default 20%) |
| EV charger energy sensor | Optional. Shows how much of the extra cost was car charging |

If the Energy dashboard is not ready, the form tells you what to set up first.

<img src="https://raw.githubusercontent.com/sh-projects-max1/powerwall-recall-cost/main/docs/images/setup-form.png" alt="The setup form" width="420">

## What you get

- **Extra cost**: the running figure, in your currency. Updated 20 minutes past
  every hour. It also appears as a sensor you can put on any dashboard.
- **Extra grid energy** (kWh) and, if you chose an EV sensor, **EV share**.
- A **Create claim report** button on the device page. Press it and a
  notification appears with links to a PDF and a CSV. Both are also saved in
  `powerwall_recall_cost` inside your Home Assistant config folder.

<img src="https://raw.githubusercontent.com/sh-projects-max1/powerwall-recall-cost/main/docs/images/device-page.png" alt="The device page with Extra cost, Extra grid energy, EV share and the Create claim report button" width="300">
<img src="https://raw.githubusercontent.com/sh-projects-max1/powerwall-recall-cost/main/docs/images/notification.png" alt="The notification with links to the PDF and CSV" width="420">

Email the PDF (and the CSV if asked) to the address in your Tesla notice.
The report looks like this (made-up details):

<img src="https://raw.githubusercontent.com/sh-projects-max1/powerwall-recall-cost/main/docs/images/report-page1.png" alt="Page 1 of the claim report" width="600">

<img src="https://raw.githubusercontent.com/sh-projects-max1/powerwall-recall-cost/main/docs/images/report-page2.png" alt="Page 2 of the claim report: the day-by-day table" width="600">

To add your name, address, serial numbers or Tesla reference to the report, or
to enter the date your battery was replaced (counting then stops), open the
integration and choose **Configure**.

## How it works, and its limits

Each hour the integration runs a modelled copy of your site with all its batteries
working, using your real house load and solar. Extra cost = what you really paid
the grid minus what the model would have paid. Because no model is perfect, it
is first run on the 14 days before the fault, and its average daily error is
taken off. The full method is in [docs/METHOD.md](docs/METHOD.md).

- It is an **estimate**. Small differences from your real bills are normal.
- It needs Home Assistant's hourly energy and cost history from 14 days before
  the fault onward (the prices come from that cost history). Home Assistant keeps
  it indefinitely. If your Energy dashboard or its prices were set up after that,
  the model check is weaker or missing, and the report says so.
- Hours with missing data are skipped and listed in the report.
- It assumes 13.5 kWh and 5 kW per Powerwall 2 (changeable under Configure).

## Without Home Assistant

Use the [web page](https://sh-projects-max1.github.io/powerwall-recall-cost/). It
runs in your browser (your files never leave it) and gives the same figures and
the same PDF and CSV report. Bring your data one of two ways:

- export each day from the Tesla app (Energy → Day → ⋯ → Download My Data) and
  drop the files on the page, or
- run the experimental [helper script](docs/HELPER.md), which saves the whole
  date range in one file.

Then enter your battery details and your electricity plan.

Instead of typing your electricity prices, you can look up your plan: enter your
postcode, pick your retailer and plan, and the price tables are filled in. The
page downloads the retailer's public price list from the government's Energy Made
Easy (Consumer Data Right data); your postcode is used in your browser only and
is never sent. These are the plan's prices today, not historic ones, so edit the
tables if you paid something different during the outage.

## Support

Free, and built by an owner caught by the same recall. If it helped with your
claim, you can [buy me a coffee](https://buymeacoffee.com/shanehughei).

Licence: MIT.
