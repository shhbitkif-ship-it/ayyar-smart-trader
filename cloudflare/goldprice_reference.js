const ENDPOINT = "https://api.goldprice.dev/v1/prices?symbol=XAU-USD-SPOT&include=sources";
const MAX_AGE_SECONDS = 20 * 60;

export async function fetchGoldPriceReference(fetchImpl=fetch, now=Date.now()) {
  const base = {
    provider: "GOLDPRICE_DEV",
    symbol: "XAU-USD-SPOT",
    role: "REFERENCE_ONLY",
    signal_eligible: false,
    execution_enabled: false
  };
  try {
    const response = await fetchImpl(ENDPOINT, {
      method: "GET",
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(10000)
    });
    if (!response.ok) {
      return { ...base, status: "UNAVAILABLE", reason: "HTTP_" + response.status };
    }
    const payload = await response.json();
    const item = Array.isArray(payload?.symbols)
      ? payload.symbols.find(value => value?.symbol === "XAU" &&
          value?.quote_currency === "USD" && value?.unit === "troy_ounce" &&
          value?.contract_type === "spot")
      : null;
    if (!item || typeof item.price !== "string" ||
        !/^(?:0|[1-9]\\d*)(?:\\.\\d+)?$/.test(item.price) ||
        !Number.isFinite(Number(item.price)) || Number(item.price) <= 0 ||
        typeof item.is_stale !== "boolean" || typeof item.computed_at !== "string" ||
        payload.delayed_minutes !== 15) {
      return { ...base, status: "INVALID_RESPONSE",
        reason: "PRICE_SCHEMA_OR_DELAY_METADATA_INVALID" };
    }
    const computedAt = Date.parse(item.computed_at);
    const ageSeconds = (now - computedAt) / 1000;
    const fresh = Number.isFinite(computedAt) && ageSeconds >= -30 &&
      ageSeconds <= MAX_AGE_SECONDS && item.is_stale === false;
    const sources = Array.isArray(item.sources)
      ? item.sources.slice(0, 10).map(source => ({
          source: typeof source?.source === "string" ? source.source.slice(0, 80) : null,
          display_name: typeof source?.display_name === "string" ? source.display_name.slice(0, 80) : null,
          fetched_at: typeof source?.fetched_at === "string" ? source.fetched_at : null,
          source_timestamp: typeof source?.source_timestamp === "string" ? source.source_timestamp : null
        }))
      : [];
    return {
      ...base,
      status: fresh ? "PROBE_PASSED" : "STALE",
      price_usd_per_troy_ounce: item.price,
      computed_at: item.computed_at,
      age_seconds: Number.isFinite(ageSeconds) ? Math.round(ageSeconds) : null,
      delayed_minutes: payload.delayed_minutes,
      provider_stale_flag: item.is_stale,
      source_evidence: sources,
      note: "Keyless price is delayed by 15 minutes. This diagnostic is a delayed cross-check only; it is not an independent live feed or an OHLC source."
    };
  } catch (error) {
    return { ...base, status: "UNAVAILABLE",
      reason: String(error?.message || "GoldPrice.dev request failed").slice(0, 180) };
  }
}
