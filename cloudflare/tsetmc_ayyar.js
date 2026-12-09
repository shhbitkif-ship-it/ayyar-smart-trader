const BASE = "https://cdn.tsetmc.com/api";
const SYMBOL = "عیار";
const MAX_QUOTE_AGE_SECONDS = 24 * 60 * 60;

function normalizePersian(value) {
  return String(value ?? "").replace(/[يى]/g, "ی").replace(/ك/g, "ک").replace(/\s+/g, "").trim();
}

function finitePositive(value) {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? number : null;
}

function numericOrNull(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : null;
}

function tsetmcTimestamp(dateValue, timeValue) {
  const date = String(dateValue ?? "");
  const time = String(timeValue ?? "").padStart(6, "0");
  if (!/^\d{8}$/.test(date) || !/^\d{6}$/.test(time)) return null;
  const year = Number(date.slice(0, 4));
  const month = Number(date.slice(4, 6));
  const day = Number(date.slice(6, 8));
  const hour = Number(time.slice(0, 2));
  const minute = Number(time.slice(2, 4));
  const second = Number(time.slice(4, 6));
  if (month < 1 || month > 12 || day < 1 || day > 31 ||
      hour > 23 || minute > 59 || second > 59) return null;
  // TSETMC market timestamps are Tehran local time (UTC+03:30).
  const stamp = Date.UTC(year, month - 1, day, hour, minute, second) - 210 * 60 * 1000;
  const check = new Date(stamp + 210 * 60 * 1000);
  if (check.getUTCFullYear() !== year || check.getUTCMonth() !== month - 1 ||
      check.getUTCDate() !== day) return null;
  return new Date(stamp).toISOString();
}

async function getJson(path) {
  const response = await fetch(BASE + path, {
    method: "GET",
    headers: {
      "Accept": "application/json, text/plain, */*",
      "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
      "Origin": "https://www.tsetmc.com",
      "Referer": "https://www.tsetmc.com/",
      "User-Agent": "Mozilla/5.0 (compatible; AyyarSmartTrader/1.0; +https://github.com/shhbitkif-ship-it/ayyar-smart-trader)"
    },
    signal: AbortSignal.timeout(12000)
  });
  if (!response.ok) throw new Error("TSETMC_HTTP_" + response.status);
  const text = await response.text();
  if (!text || text.length > 2_000_000) throw new Error("TSETMC_RESPONSE_EMPTY_OR_TOO_LARGE");
  let body;
  try { body = JSON.parse(text); }
  catch { throw new Error("TSETMC_RESPONSE_NOT_JSON"); }
  if (!body || typeof body !== "object" || Array.isArray(body)) throw new Error("TSETMC_RESPONSE_SCHEMA_INVALID");
  return body;
}

function unwrap(body, key) {
  const value = body[key];
  if (value && typeof value === "object") return value;
  throw new Error("TSETMC_" + key.toUpperCase() + "_MISSING");
}

function normalizeOrderBook(rows) {
  if (!Array.isArray(rows)) return { status: "UNAVAILABLE", buy: [], sell: [] };
  const buy = [], sell = [];
  for (const row of rows) {
    if (!row || typeof row !== "object") continue;
    const level = Number(row.number);
    const bidPrice = finitePositive(row.pMeDem ?? row.pd);
    const askPrice = finitePositive(row.pMeOf ?? row.po);
    const bidVolume = numericOrNull(row.qTitMeDem ?? row.qd);
    const askVolume = numericOrNull(row.qTitMeOf ?? row.qo);
    if (level >= 1 && level <= 5 && Number.isInteger(level)) {
      if (bidPrice !== null) buy.push({ level, price_rial: bidPrice, volume: bidVolume, orders: numericOrNull(row.zOrdMeDem ?? row.zd) });
      if (askPrice !== null) sell.push({ level, price_rial: askPrice, volume: askVolume, orders: numericOrNull(row.zOrdMeOf ?? row.zo) });
    }
  }
  buy.sort((a,b)=>a.level-b.level);
  sell.sort((a,b)=>a.level-b.level);
  return { status: buy.length || sell.length ? "AVAILABLE" : "EMPTY_OR_MARKET_CLOSED", buy, sell };
}

export async function fetchTsetmcAyyarDiagnostic() {
  const checkedAt = new Date().toISOString();
  try {
    const searchBody = await getJson("/Instrument/GetInstrumentSearch/" + encodeURIComponent(SYMBOL));
    const matches = unwrap(searchBody, "instrumentSearch");
    if (!Array.isArray(matches)) throw new Error("TSETMC_INSTRUMENT_SEARCH_SCHEMA_INVALID");
    const instrument = matches.find(item =>
      item && normalizePersian(item.lVal18AFC) === normalizePersian(SYMBOL) &&
      /^\d{10,22}$/.test(String(item.insCode ?? ""))
    );
    if (!instrument) {
      return {
        status: "SYMBOL_NOT_FOUND", provider: "TSETMC", symbol: SYMBOL,
        checked_at: checkedAt, signal_eligible: false, execution_enabled: false,
        reason: "EXACT_SYMBOL_MATCH_NOT_FOUND"
      };
    }

    const insCode = String(instrument.insCode);
    const quoteBody = await getJson("/ClosingPrice/GetClosingPriceInfo/" + insCode);
    const quote = unwrap(quoteBody, "closingPriceInfo");
    const lastPrice = finitePositive(quote.pDrCotVal);
    const closingPrice = finitePositive(quote.pClosing);
    const timestamp = tsetmcTimestamp(quote.dEven, quote.hEven);
    if (lastPrice === null || closingPrice === null || !timestamp)
      throw new Error("TSETMC_QUOTE_REQUIRED_FIELDS_INVALID");

    const [bookResult, etfResult] = await Promise.all([
      getJson("/BestLimits/" + insCode).then(value=>({value})).catch(error=>({error})),
      getJson("/Fund/GetETFByInsCode/" + insCode).then(value=>({value})).catch(error=>({error}))
    ]);
    const ageSeconds = Math.round((Date.now() - Date.parse(timestamp)) / 1000);
    const stale = !Number.isFinite(ageSeconds) || ageSeconds < -300 || ageSeconds > MAX_QUOTE_AGE_SECONDS;
    const book = bookResult.error
      ? {status:"UNAVAILABLE",buy:[],sell:[]}
      : normalizeOrderBook(unwrap(bookResult.value, "bestLimits"));
    let nav = null;
    let navStatus = "UNAVAILABLE";
    if(!etfResult.error) {
      const etfValue = etfResult.value.etf;
      if(etfValue && typeof etfValue==="object") {
        nav = finitePositive(etfValue.pRedTran ?? etfValue.pSubTran);
        navStatus = nav===null ? "EMPTY" : "AVAILABLE";
      } else navStatus = "EMPTY";
    }
    const result = {
      status: stale ? "STALE_REFERENCE" : "REFERENCE_ONLY",
      provider: "TSETMC",
      symbol: SYMBOL,
      instrument_name: String(instrument.lVal30 ?? SYMBOL).slice(0, 120),
      ins_code: insCode,
      checked_at: checkedAt,
      quote_at: timestamp,
      quote_age_seconds: ageSeconds,
      stale,
      currency_unit: "IRR",
      prices: {
        last_trade_rial: lastPrice,
        closing_rial: closingPrice,
        previous_close_rial: finitePositive(quote.priceYesterday),
        open_rial: finitePositive(quote.priceFirst ?? quote.pf),
        low_rial: finitePositive(quote.priceMin),
        high_rial: finitePositive(quote.priceMax),
        nav_redemption_rial: nav
      },
      optional_data: {
        order_book_status: book.status,
        nav_status: navStatus,
        order_book_error: bookResult.error ? String(bookResult.error?.message||"unavailable").slice(0,120) : null,
        nav_error: etfResult.error ? String(etfResult.error?.message||"unavailable").slice(0,120) : null
      },
      activity: {
        trade_count: numericOrNull(quote.zTotTran),
        traded_volume: numericOrNull(quote.qTotTran5J),
        traded_value_rial: numericOrNull(quote.qTotCap)
      },
      order_book: book,
      provenance: {
        source: "TSETMC CDN JSON API",
        endpoints: ["Instrument/GetInstrumentSearch", "ClosingPrice/GetClosingPriceInfo", "BestLimits", "Fund/GetETFByInsCode"],
        independence_verified: false,
        note: "Official exchange-domain data endpoint; public API schema and availability are not contractually guaranteed."
      },
      signal_eligible: false,
      execution_enabled: false
    };
    return result;
  } catch (error) {
    return {
      status: "UNAVAILABLE",
      provider: "TSETMC",
      symbol: SYMBOL,
      checked_at: checkedAt,
      reason: String(error?.message || "TSETMC diagnostic failed").slice(0, 240),
      signal_eligible: false,
      execution_enabled: false
    };
  }
}
