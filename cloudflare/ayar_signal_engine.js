// Deterministic, free, on-worker AYAR analysis council.
// These are bounded specialist agents, not paid LLM/API calls.
const finite = value => Number.isFinite(Number(value));
const round = value => Number.isFinite(value) ? Number(value.toFixed(4)) : null;
const ema = (values, period) => {
  if (values.length < period) return [];
  const alpha = 2 / (period + 1);
  const out = [values.slice(0, period).reduce((a,b)=>a+b,0) / period];
  for (const value of values.slice(period)) out.push(alpha*value+(1-alpha)*out[out.length-1]);
  return out;
};
const blocked = (agent, reasons, metrics={}) => ({agent,status:"BLOCKED",reasons,metrics});

export function runAyarAgentCouncil({market,history,now=Date.now(),config={}}={}) {
  const agents = {};
  const rows = Array.isArray(history?.series) ? history.series : [];
  const prices = rows.map(row=>Number(row?.price));
  const dates = rows.map(row=>String(row?.date||""));
  const isRealDate = value => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const parsed = new Date(value + "T00:00:00.000Z");
    return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0,10) === value;
  };
  const validHistory = rows.length>=60 && prices.every(v=>Number.isFinite(v)&&v>0) &&
    dates.every((d,i)=>isRealDate(d)&&(i===0||d>dates[i-1]));
  const quoteAt = Date.parse(market?.quote_at||"");
  const navAt = Date.parse(market?.nav_at||"");
  const quoteAge = Number.isFinite(quoteAt)?(now-quoteAt)/1000:null;
  const navAge = Number.isFinite(navAt)?(now-navAt)/1000:null;
  const dataReasons=[];
  if(market?.symbol!=="AYAR" || !/^\d{8,20}$/.test(String(market?.ins_code||""))) dataReasons.push("AYAR_IDENTITY_NOT_VERIFIED");
  if(market?.status!=="LIVE") dataReasons.push("LIVE_TSETMC_SNAPSHOT_REQUIRED");
  if(!Number.isFinite(quoteAge)||quoteAge< -30||quoteAge>120) dataReasons.push("QUOTE_STALE_OR_INVALID");
  if(!Number.isFinite(navAge)||navAge< -30||navAge>120) dataReasons.push("NAV_STALE_OR_INVALID");
  if(!validHistory) dataReasons.push("AT_LEAST_60_VALID_DAILY_CLOSINGS_REQUIRED");
  agents.data_quality = dataReasons.length
    ? blocked("Data Quality Agent",dataReasons,{history_points:rows.length,quote_age_seconds:round(quoteAge),nav_age_seconds:round(navAge)})
    : {agent:"Data Quality Agent",status:"PASS",reasons:[],metrics:{history_points:rows.length,quote_age_seconds:round(quoteAge),nav_age_seconds:round(navAge)}};

  let technical = null;
  if(validHistory) {
    const fast=ema(prices,20),slow=ema(prices,50);
    const changes=prices.slice(1).map((v,i)=>v-prices[i]);
    const gains=changes.slice(-14).map(v=>Math.max(0,v));
    const losses=changes.slice(-14).map(v=>Math.max(0,-v));
    const avgGain=gains.reduce((a,b)=>a+b,0)/14,avgLoss=losses.reduce((a,b)=>a+b,0)/14;
    const rsi=avgLoss===0?100:100-(100/(1+avgGain/avgLoss));
    const last=prices.at(-1),ema20=fast.at(-1),ema50=slow.at(-1);
    const trend=ema20>ema50?"BULLISH":ema20<ema50?"BEARISH":"NEUTRAL";
    const buy=trend==="BULLISH"&&last>ema20&&rsi>=50&&rsi<70;
    const sell=trend==="BEARISH"&&last<ema20&&rsi>30&&rsi<=50;
    technical={trend,rsi_14:round(rsi),ema20:round(ema20),ema50:round(ema50),last_daily_close:round(last),
      candidate:buy?"BUY":sell?"SELL":"NO_TRADE",last_date:dates.at(-1)};
    agents.technical = {agent:"Technical Analysis Agent",status:"ANALYZED",reasons:[],metrics:technical};
  } else agents.technical=blocked("Technical Analysis Agent",["INSUFFICIENT_OR_INVALID_DAILY_HISTORY"]);

  const spread=Number(market?.order_book_spread_bps);
  const bidDepth=Number(market?.order_book_bid_depth_rial);
  const askDepth=Number(market?.order_book_ask_depth_rial);
  const turnover=Number(market?.daily_traded_value_rial);
  const liquidityReasons=[];
  const maxSpread=Number(config.max_spread_bps);
  const minDailyTurnover=Number(config.min_daily_traded_value_rial);
  const minBid=Number(config.min_bid_depth_rial),minAsk=Number(config.min_ask_depth_rial);
  if(!Number.isFinite(maxSpread)||maxSpread<=0) liquidityReasons.push("MAX_SPREAD_LIMIT_NOT_CONFIGURED");
  else if(!Number.isFinite(spread)||spread>maxSpread) liquidityReasons.push("SPREAD_LIMIT_FAILED");
  if(!Number.isFinite(minDailyTurnover)||minDailyTurnover<=0) liquidityReasons.push("MIN_DAILY_TURNOVER_LIMIT_NOT_CONFIGURED");
  else if(!Number.isFinite(turnover)||turnover<minDailyTurnover) liquidityReasons.push("DAILY_TURNOVER_BELOW_LIMIT");
  if(!Number.isFinite(minBid)||minBid<=0||!Number.isFinite(minAsk)||minAsk<=0) liquidityReasons.push("ORDER_BOOK_DEPTH_LIMITS_NOT_CONFIGURED");
  else {
    if(!Number.isFinite(bidDepth)||bidDepth<minBid) liquidityReasons.push("BID_DEPTH_FAILED");
    if(!Number.isFinite(askDepth)||askDepth<minAsk) liquidityReasons.push("ASK_DEPTH_FAILED");
  }
  if(!Number.isFinite(turnover)||turnover<=0) liquidityReasons.push("VERIFIED_DAILY_TURNOVER_UNAVAILABLE");
  agents.liquidity=liquidityReasons.length
    ?blocked("Liquidity Agent",liquidityReasons,{spread_bps:round(spread),bid_depth_rial:round(bidDepth),ask_depth_rial:round(askDepth),daily_traded_value_rial:round(turnover)})
    :{agent:"Liquidity Agent",status:"PASS",reasons:[],metrics:{spread_bps:round(spread),bid_depth_rial:round(bidDepth),ask_depth_rial:round(askDepth),daily_traded_value_rial:round(turnover),min_daily_traded_value_rial:round(minDailyTurnover)}};

  const premium=Number(market?.premium_discount_pct);
  const maxPremium=Number(config.max_abs_nav_premium_pct??1.5);
  const navReasons=[];
  if(!Number.isFinite(premium)) navReasons.push("NAV_PREMIUM_DISCOUNT_UNAVAILABLE");
  if(!Number.isFinite(maxPremium)||maxPremium<0) navReasons.push("NAV_PREMIUM_LIMIT_INVALID");
  else if(Number.isFinite(premium)&&Math.abs(premium)>maxPremium) navReasons.push("NAV_PREMIUM_DISCOUNT_OUTSIDE_LIMIT");
  agents.nav=navReasons.length?blocked("NAV & Premium Agent",navReasons,{premium_discount_pct:round(premium),max_abs_premium_pct:round(maxPremium)})
    :{agent:"NAV & Premium Agent",status:"PASS",reasons:[],metrics:{premium_discount_pct:round(premium),max_abs_premium_pct:round(maxPremium)}};

  const riskReasons=[];
  if(!technical||technical.candidate==="NO_TRADE") riskReasons.push("NO_CONFIRMED_DAILY_TREND_SETUP");
  if(!finite(market?.price)||Number(market.price)<=0) riskReasons.push("VALID_LIVE_PRICE_REQUIRED");
  const riskPct=Number(config.risk_per_trade_pct??1);
  if(!Number.isFinite(riskPct)||riskPct<=0) riskReasons.push("RISK_PER_TRADE_LIMIT_INVALID");
  else if(riskPct>1) riskReasons.push("RISK_PER_TRADE_ABOVE_1_PERCENT");
  agents.risk=riskReasons.length?blocked("Risk Manager Agent",riskReasons,{risk_per_trade_pct:Number.isFinite(riskPct)?riskPct:null})
    :{agent:"Risk Manager Agent",status:"PASS",reasons:[],metrics:{risk_per_trade_pct:riskPct}};

  const hardGates=["data_quality","liquidity","nav","risk"];
  const failures=hardGates.filter(name=>agents[name].status!=="PASS");
  const candidate=technical?.candidate||"NO_TRADE";
  const signal=failures.length?"NO_TRADE":candidate;
  agents.coordinator={agent:"Council Coordinator",status:signal==="NO_TRADE"?"WAITING":"CONSENSUS",
    reasons:failures.flatMap(name=>agents[name].reasons||[]),metrics:{candidate,failed_gates:failures}};
  return {symbol:"AYAR",signal,decision:signal==="BUY"?"بخر":signal==="SELL"?"بفروش":"فعلاً صبر کن",
    data_status:agents.data_quality.status,agents,technical,signal_eligible:signal!=="NO_TRADE",
    confidence_type:"technical_confluence_not_probability",execution_enabled:false,mode:"PAPER_ONLY",
    risk_per_trade_pct:Number.isFinite(riskPct)?riskPct:null,
    warning:"این شورا از عامل‌های قطعی و رایگان داخل Worker تشکیل شده است؛ تا عبور همه گیت‌های داده، نقدشوندگی، NAV و ریسک هیچ سیگنال جهت‌دار صادر نمی‌شود. سفارش واقعی غیرفعال است."};
}
