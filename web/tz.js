// Time-zone helpers built on Intl (so daylight saving is right). Times are epoch milliseconds.
export const HOUR_MS = 3600000;

const fmts = new Map();
function fmt(tz) {
  if (!fmts.has(tz)) {
    fmts.set(tz, new Intl.DateTimeFormat("en-AU", {
      timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", weekday: "short",
    }));
  }
  return fmts.get(tz);
}

/** Local calendar parts of an instant: {y, m, d, h, mi, dow} (dow: 0 = Sunday). */
export function localParts(ms, tz) {
  const p = {};
  for (const { type, value } of fmt(tz).formatToParts(ms)) p[type] = value;
  return {
    y: +p.year, m: +p.month, d: +p.day, h: +p.hour, mi: +p.minute,
    dow: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(p.weekday),
  };
}

const two = (n) => String(n).padStart(2, "0");

/** The local date of an instant as "YYYY-MM-DD". */
export function localDate(ms, tz) {
  const p = localParts(ms, tz);
  return `${p.y}-${two(p.m)}-${two(p.d)}`;
}

/** The instant at which the wall clock in `tz` reads y-m-d h:mi (the later one if it happens twice). */
export function zonedToUtc(y, m, d, h, mi, tz) {
  const wall = Date.UTC(y, m - 1, d, h, mi);
  let guess = wall;
  for (let i = 0; i < 3; i++) {
    const p = localParts(guess, tz);
    guess += wall - Date.UTC(p.y, p.m - 1, p.d, p.h, p.mi);
  }
  return guess;
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
  "September", "October", "November", "December"];

/** "18 December 2026" or, with time, "18 December 2026, 08:30" (like Python's %d %B %Y, %H:%M). */
export function longDate(ms, tz, withTime = false) {
  const p = localParts(ms, tz);
  const day = `${two(p.d)} ${MONTHS[p.m - 1]} ${p.y}`;
  return withTime ? `${day}, ${two(p.h)}:${two(p.mi)}` : day;
}
