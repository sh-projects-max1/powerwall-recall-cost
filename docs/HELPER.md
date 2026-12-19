# The helper script (experimental)

`tools/tesla_history.py` saves your Powerwall's 5-minute energy history for any date range
into one file, which the [web page](https://sh-projects-max1.github.io/powerwall-recall-cost/)
reads. Use it if you would rather not export one file per day from the Tesla app.

**Experimental:** it uses Tesla's unofficial owner API, which Tesla may change or switch off.
If it stops working, use the Tesla app's Day exports instead. Your Tesla password is only ever
typed on Tesla's own sign-in page. The script keeps the sign-in in memory only: it never writes
it to disk or shows it, and it forgets it when it ends. The file it writes holds energy figures only.

## Mac

1. Download `tesla_history.py` from the web page (or this repository) into your Downloads folder.
2. Open **Terminal** (Cmd+Space, type Terminal).
3. Type `cd ~/Downloads` and press Return, then `python3 tesla_history.py` and press Return.
   If the Mac offers to install developer tools, accept, wait, and run it again.

## Windows

1. Install Python from <https://www.python.org/downloads/> (tick **Add python.exe to PATH**).
2. Open **Command Prompt** (Start, type cmd) and run `py -m pip install tzdata` once.
3. Download `tesla_history.py` into your Downloads folder, then run:
   `cd %USERPROFILE%\Downloads` and `py tesla_history.py`.

## What you will see

1. Your browser opens Tesla's sign-in page. Sign in there (and approve the code if asked).
2. Tesla then shows a **"Page not found"** page. That is expected. Copy the whole address from
   the address bar and paste it into the script window (right-click pastes on Windows), then Return.
3. It asks for the date the Powerwall went out of service, the first day and the last day to save
   (press Return to accept the suggestions: 14 days before the fault, to today).
4. It prints a line per day, pausing a second between days, then saves
   `tesla-history-<from>-<to>.csv` in the same folder.

If Tesla stops it part way, it keeps and saves what it fetched. Run it again later for the rest.

## What to do with the file

Open the web page, drop the file on it (you can mix it with Tesla app files), fill in the form and
download your PDF and CSV report.
