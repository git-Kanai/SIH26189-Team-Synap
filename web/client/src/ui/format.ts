// Python's number and date formatting, so a figure on a web table reads
// exactly as it does on the desktop's.

/**
 * `f"{x:.{digits}f}"`. JavaScript's toFixed breaks an exact tie upwards;
 * Python breaks it to even, 0.125 is "0.12" there and "0.13" here without
 * this. A tie is only possible when the value's exact decimal expansion stops
 * one digit past the cut, which toFixed(100) shows.
 */
export function pyFixed(x: number, digits: number): string {
  if (!Number.isFinite(x)) return String(x);
  const exact = Math.abs(x).toFixed(100);
  const point = exact.indexOf(".");
  const tail = exact.slice(point + 1 + digits);
  if (/^50*$/.test(tail)) {
    const head = exact.slice(0, point + 1 + digits).replace(/\.$/, "");
    const lastDigit = Number(head[head.length - 1]);
    const down = head;
    const up = (Math.abs(x) + 0.5 * 10 ** -digits).toFixed(digits);
    const chosen = lastDigit % 2 === 0 ? down : up;
    return x < 0 ? `-${chosen}` : chosen;
  }
  return x.toFixed(digits);
}

/** `f"{x:+.{digits}f}"`. */
export function pySigned(x: number, digits: number): string {
  const body = pyFixed(x, digits);
  return body.startsWith("-") ? body : `+${body}`;
}

/** `f"{x:.{digits}%}"`, Python multiplies by 100 first, in floating point. */
export function pyPercent(x: number, digits = 0): string {
  return `${pyFixed(x * 100, digits)}%`;
}

/** `f"{x:,.{digits}f}"`. */
export function pyGrouped(x: number, digits: number): string {
  const body = pyFixed(x, digits);
  const negative = body.startsWith("-");
  const [whole, frac] = (negative ? body.slice(1) : body).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${negative ? "-" : ""}${grouped}${frac !== undefined ? "." + frac : ""}`;
}

/**
 * `str(x)` for a value the engine holds as a float. JSON drops the ".0" of a
 * whole float, which Python's str() prints.
 */
export function pyFloat(x: number): string {
  return Number.isInteger(x) ? `${x}.0` : String(x);
}

/** `str(datetime)` from the API's ISO-8601: "2019-05-10 09:15:00". */
export function pyDateTime(iso: string | null | undefined): string {
  return iso ? iso.replace("T", " ") : "";
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

interface Parts { y: string; mo: string; d: string; h: string; mi: string; s: string }

function parts(iso: string): Parts {
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?/.exec(iso);
  if (!m) return { y: "", mo: "", d: "", h: "", mi: "", s: "" };
  return { y: m[1], mo: m[2], d: m[3], h: m[4], mi: m[5], s: m[6] ?? "00" };
}

/** `strftime("%Y-%m-%d %H:%M")`. */
export function minuteStamp(iso: string): string {
  const p = parts(iso);
  return `${p.y}-${p.mo}-${p.d} ${p.h}:${p.mi}`;
}

/** `strftime("%H:%M")`. */
export function clockTime(iso: string): string {
  const p = parts(iso);
  return `${p.h}:${p.mi}`;
}

/** `strftime("%d %b %Y")`. */
export function dayMonthYear(iso: string): string {
  const p = parts(iso);
  return `${p.d} ${MONTHS[Number(p.mo) - 1] ?? ""} ${p.y}`;
}

/** Seconds since the epoch, reading the timestamp as naive wall-clock time. */
export function naiveSeconds(iso: string): number {
  const p = parts(iso);
  return Date.UTC(+p.y, +p.mo - 1, +p.d, +p.h, +p.mi, +p.s) / 1000;
}

export function plural(count: number, one: string, many: string): string {
  return count === 1 ? one : many;
}

// ---------------------------------------------------------------------------

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();

/** `zlib.crc32` of the UTF-8 bytes. */
export function crc32(text: string): number {
  let crc = 0xffffffff;
  for (const byte of new TextEncoder().encode(text)) {
    crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}
