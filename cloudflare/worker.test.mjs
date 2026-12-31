import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import worker, { classifyOhlcProviderFailure, classifyXauWeekendSession, isProviderFreshnessMetadataConsistent, validateArchivedSignalForTrade } from "./worker_core.js";
import { calculateLegacyPaperBalance, calculatePaperEntryFee, calculatePaperSettlement, ledgerEventReplayMatches } from "./ledger_math.mjs";

const originalFetch = globalThis.fetch;
const freshItems = [
  ["gold-18k","IRT",7200000],["gold-24k","IRT",9600000],
  ["gold-mesghal","IRT",31200000],["coin-emami","IRT",78000000],
  ["coin-half","IRT",42000000],["coin-quarter","IRT",25000000],
  ["usd","IRT",70000],["xau","USD",2650]
].map(([id,unit,price]) => ({id,unit,price,updated_utc:new Date().toISOString(),stale:false}));
const xausSpotFixture = (stamp=new Date().toISOString()) => ({
  data_state:{status:"fresh",as_of:stamp,age_seconds:1},
  spot_usd_oz:2650,
  xau:{unit:"oz",currency:"USD"},
  updated_at:stamp
});

test("paper ledger fee and settlement math reconciles BUY and SELL positions",()=>{
  const buyEntryFee=calculatePaperEntryFee(0.1,2000,5);
  const buyExitFee=calculatePaperEntryFee(0.1,2010,5);
  const buy=calculatePaperSettlement({side:"BUY",quantity:0.1,entryPrice:2000,
    exitPrice:2010,entryFee:buyEntryFee,exitFee:buyExitFee});
  assert.equal(buyEntryFee,0.1);
  assert.equal(buy.gross,1);
  assert.equal(buy.totalFees,0.2005);
  assert.equal(buy.realizedPnl,0.7995);
  assert.equal(buy.ledgerCloseAmount,0.8995);
  assert.ok(Math.abs((10000-buyEntryFee+buy.ledgerCloseAmount)-(10000+buy.realizedPnl))<1e-10);

  const sellEntryFee=calculatePaperEntryFee(0.2,100,10);
  const sellExitFee=calculatePaperEntryFee(0.2,105,10);
  const sell=calculatePaperSettlement({side:"SELL",quantity:0.2,entryPrice:100,
    exitPrice:105,entryFee:sellEntryFee,exitFee:sellExitFee});
  assert.equal(sell.gross,-1);
  assert.equal(sell.realizedPnl,-1.041);
  assert.equal(sell.ledgerCloseAmount,-1.021);
  assert.ok(Math.abs((5000-sellEntryFee+sell.ledgerCloseAmount)-(5000+sell.realizedPnl))<1e-10);
});

test("legacy paper balance ignores unverified partial ledger rows",()=>{
  const balance=calculateLegacyPaperBalance({
    startingCapital:10000,realizedPnl:125,openFees:4
  });
  assert.equal(balance,10121);
  assert.throws(()=>calculateLegacyPaperBalance({
    startingCapital:10000,realizedPnl:Infinity,openFees:4
  }),/INVALID_LEGACY_PAPER_BALANCE_INPUT/);
  assert.throws(()=>calculateLegacyPaperBalance({
    startingCapital:10000,realizedPnl:125,openFees:-1
  }),/INVALID_LEGACY_PAPER_BALANCE_INPUT/);
});

test("paper ledger idempotency accepts only exact event replays",()=>{
  const original={event_type:"TRADE_CLOSED",amount:12.5,metadata_json:JSON.stringify({
    trade_id:"trade-1",symbol:"XAUUSD",realized_pnl:12.5
  }),created_at:"2026-11-25T08:00:00.000Z"};
  const event={eventType:"TRADE_CLOSED",amount:12.5,
    metadata:{realized_pnl:12.5,symbol:"XAUUSD",trade_id:"trade-1"},
    createdAt:"2026-11-25T08:00:00.000Z"};
  assert.equal(ledgerEventReplayMatches(original,event),true);
  assert.equal(ledgerEventReplayMatches(original,{...event,amount:12.6}),false);
  assert.equal(ledgerEventReplayMatches(original,{...event,createdAt:"2026-11-25T08:01:00.000Z"}),false);
  assert.equal(ledgerEventReplayMatches(original,{...event,metadata:{...event.metadata,trade_id:"trade-2"}}),false);
  assert.equal(ledgerEventReplayMatches({...original,metadata_json:"not-json"},event),false);
  assert.equal(ledgerEventReplayMatches(null,event),false);
});

test("paper ledger fee and settlement math rejects invalid and non-finite values",()=>{
  assert.throws(()=>calculatePaperEntryFee(0,100,5),/INVALID_PAPER_FEE_INPUT/);
  assert.throws(()=>calculatePaperEntryFee(1,100,1001),/INVALID_PAPER_FEE_INPUT/);
  assert.throws(()=>calculatePaperEntryFee(1,Infinity,5),/INVALID_PAPER_FEE_INPUT/);
  assert.throws(()=>calculatePaperSettlement({side:"HOLD",quantity:1,entryPrice:100,
    exitPrice:101,entryFee:0,exitFee:0}),/INVALID_PAPER_SETTLEMENT_INPUT/);
  assert.throws(()=>calculatePaperSettlement({side:"BUY",quantity:1,entryPrice:100,
    exitPrice:101,entryFee:-1,exitFee:0}),/INVALID_PAPER_SETTLEMENT_INPUT/);
});

test("XAU weekend session estimate follows New York Friday close and Sunday open across DST",()=>{
  const at=value=>Date.parse(value);
  assert.equal(classifyXauWeekendSession(at("2026-11-27T21:30:00Z")).status,"NOT_WEEKEND_CLOSED");
  assert.equal(classifyXauWeekendSession(at("2026-11-27T22:30:00Z")).status,"WEEKEND_CLOSED_ESTIMATE");
  assert.equal(classifyXauWeekendSession(at("2026-11-28T12:00:00Z")).is_weekend_closed_estimate,true);
  assert.equal(classifyXauWeekendSession(at("2026-11-29T21:30:00Z")).is_weekend_closed_estimate,true);
  assert.equal(classifyXauWeekendSession(at("2026-11-29T22:30:00Z")).is_weekend_closed_estimate,true);
  assert.equal(classifyXauWeekendSession(at("2026-11-29T23:30:00Z")).status,"NOT_WEEKEND_CLOSED");
  assert.equal(classifyXauWeekendSession(at("2026-07-05T20:30:00Z")).is_weekend_closed_estimate,true);
  assert.equal(classifyXauWeekendSession(at("2026-07-05T22:30:00Z")).status,"NOT_WEEKEND_CLOSED");
  assert.throws(()=>classifyXauWeekendSession(NaN),/finite timestamp/);
});

test("XAUS freshness metadata age must agree with its as-of timestamp",()=>{
  assert.equal(isProviderFreshnessMetadataConsistent(10,12),true);
  assert.equal(isProviderFreshnessMetadataConsistent(10,40),true);
  assert.equal(isProviderFreshnessMetadataConsistent(10,41),false);
  assert.equal(isProviderFreshnessMetadataConsistent(0,31),false);
  assert.equal(isProviderFreshnessMetadataConsistent(-1,0),false);
  assert.equal(isProviderFreshnessMetadataConsistent(10,NaN),false);
  assert.equal(isProviderFreshnessMetadataConsistent(10,10,-1),false);
});

test("OHLC provider failures receive explicit diagnostic classes without weakening fail-closed behavior",async()=>{
  assert.equal(classifyOhlcProviderFailure("Latest completed candle is stale"),"SOURCE_STALE");
  assert.equal(classifyOhlcProviderFailure("XAUS OHLC provider data state is missing"),"FRESHNESS_METADATA_INVALID");
  assert.equal(classifyOhlcProviderFailure("XAUS OHLC provider freshness metadata is missing, invalid, or stale"),"FRESHNESS_METADATA_INVALID");
  assert.equal(classifyOhlcProviderFailure("XAUS OHLC provider data_state.as_of timestamp is missing"),"FRESHNESS_METADATA_INVALID");
  assert.equal(classifyOhlcProviderFailure("XAUS OHLC provider data_state.age_seconds is invalid"),"FRESHNESS_METADATA_INVALID");
  assert.equal(classifyOhlcProviderFailure("XAUS OHLC provider data_state.as_of timestamp is stale"),"SOURCE_STALE");
  assert.equal(classifyOhlcProviderFailure("BIQUOTE OHLC provider HTTP 503"),"PROVIDER_UNAVAILABLE");
  assert.equal(classifyOhlcProviderFailure("BIQUOTE returned duplicate candle timestamps"),"OHLC_INVALID_OR_MISSING");
  assert.equal(classifyOhlcProviderFailure("unexpected response"),"UNKNOWN_FAILURE");

  const isolatedWorker=(await import("./worker_core.js?provider-failure-diagnostics-test")).default;
  const originalFetch=globalThis.fetch;
  const originalNow=Date.now;
  Date.now=()=>Date.parse("2026-11-28T12:00:00Z");
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("xaus.com/api/v1/chart")) return new Response("unavailable",{status:503});
    if(value.includes("biquote.io/api/XAUUSD/ohlc")) return new Response("unavailable",{status:503});
    throw new Error("Unexpected provider URL: "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.confidence,0);
    assert.equal(body.execution_enabled,false);
    assert.deepEqual(body.provider_diagnostics.map(item=>item.status),
      ["PROVIDER_UNAVAILABLE","PROVIDER_UNAVAILABLE"]);
    assert.equal(body.market_data_status,"DEGRADED");
    assert.equal(body.session_estimate.status,"WEEKEND_CLOSED_ESTIMATE");
    assert.equal(body.session_estimate.reference_timezone,"America/New_York");
    assert.match(body.warning,/diagnostic only/i);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("multi-timeframe status identifies weekend closure only when both candle feeds are stale",async()=>{
  const isolatedWorker=(await import("./worker_core.js?weekend-stale-provider-status-test")).default;
  const originalFetch=globalThis.fetch;
  const originalNow=Date.now;
  Date.now=()=>Date.parse("2026-11-28T12:00:00Z");
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{
        status:"stale",as_of:"2026-11-27T18:00:00Z",age_seconds:64800
      },points:[]}),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("biquote.io/api/XAUUSD/ohlc")){
      const parsed=new URL(value);
      const interval=parsed.searchParams.get("interval");
      return new Response(JSON.stringify({symbol:"XAUUSD",interval,bars:[{
        openTime:"2026-11-27T18:00:00Z",open:4000,high:4002,low:3998,close:4001,
        volume:0,tickVolume:10,isOpen:false
      }]}),{status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected provider URL: "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.market_data_status,"MARKET_CLOSED");
    assert.equal(body.session_estimate.status,"WEEKEND_CLOSED_ESTIMATE");
    assert.deepEqual(body.provider_diagnostics.map(item=>item.status),["SOURCE_STALE","SOURCE_STALE"]);
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});



test("SiftingIO read-only diagnostic requires backend auth and remains unconfigured without a key",async()=>{
  const isolatedWorker=(await import("./worker_core.js?siftingio-diagnostic-auth-test")).default;
  const originalFetch=globalThis.fetch;
  let providerCalls=0;
  globalThis.fetch=async()=>{providerCalls++;throw new Error("Provider must not be called");};
  try{
    const url="https://unit.test/v1/internal/market/siftingio-diagnostic";
    const missing=await isolatedWorker.fetch(new Request(url),{});
    assert.equal(missing.status,401);
    const configured=await isolatedWorker.fetch(new Request(url,{headers:{
      authorization:"Bearer "+"x".repeat(40)
    }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40)});
    assert.equal(configured.status,200);
    const body=await configured.json();
    assert.equal(body.status,"NOT_CONFIGURED");
    assert.equal(body.reason,"SIFTING_API_KEY_NOT_CONFIGURED");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(providerCalls,0);
  }finally{globalThis.fetch=originalFetch;}
});

test("SiftingIO diagnostic validates fresh aggregated quote and completed 15m OHLC without authorizing signals",async()=>{
  const isolatedWorker=(await import("./worker_core.js?siftingio-diagnostic-success-test")).default;
  const originalFetch=globalThis.fetch,originalNow=Date.now;
  const now=Date.parse("2026-11-25T18:00:30Z");
  Date.now=()=>now;
  const intervalMs=900000,lastClosed=Math.floor(now/intervalMs)*intervalMs-intervalMs;
  const bars=Array.from({length:80},(_,i)=>{
    const open=4000+i*.1,close=open+.05;
    return {t:lastClosed-(79-i)*intervalMs,o:open,h:close+.1,l:open-.1,c:close,v:12};
  });
  globalThis.fetch=async(url,init={})=>{
    const value=String(url);
    if(value.includes("/v1/last/quote/commodities/XAUUSD"))
      return new Response(JSON.stringify({s:"XAUUSD",b:"4000.1",B:"10",a:"4000.3",A:"8",t:now-2000}),
        {status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/v1/hist/commodities/XAUUSD/bars")){
      assert.equal(new Headers(init.headers).get("accept-encoding"),"gzip",
        "SiftingIO commodity historical bars require gzip encoding");
      return new Response(JSON.stringify({data:bars,meta:{symbol:"XAUUSD",interval:"15m",
        as_of:new Date(now-1000).toISOString(),next_cursor:null}}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected SiftingIO URL "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/siftingio-diagnostic",{headers:{
        authorization:"Bearer "+"x".repeat(40)
      }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40),SIFTING_API_KEY:"sifting_test_key"});
    assert.equal(response.status,200);
    const body=await response.json();
    assert.equal(body.status,"PROBE_PASSED",JSON.stringify(body));
    assert.equal(body.quote.status,"FRESH");
    assert.equal(body.bars.candle_count,80);
    assert.equal(body.bars.data_quality,"CLEAN");
    assert.equal(body.provider_independence_status,"CLAIMED_NOT_VERIFIED");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("Naif read-only diagnostic requires backend auth and never exposes provider data without a key",async()=>{
  const isolatedWorker=(await import("./worker_core.js?naif-diagnostic-auth-test")).default;
  const originalFetch=globalThis.fetch;
  let providerCalls=0;
  globalThis.fetch=async()=>{providerCalls++;throw new Error("Provider must not be called");};
  try{
    const url="https://unit.test/v1/internal/market/naif-diagnostic";
    const missing=await isolatedWorker.fetch(new Request(url),{});
    assert.equal(missing.status,401);
    const configured=await isolatedWorker.fetch(new Request(url,{headers:{
      authorization:"Bearer "+"x".repeat(40)
    }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40)});
    assert.equal(configured.status,502);
    const body=await configured.json();
    assert.equal(body.reason,"NAIF_KEY_NOT_CONFIGURED");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(providerCalls,0);
  }finally{globalThis.fetch=originalFetch;}
});

test("Naif diagnostic validates minute rate and completed candles without enabling signals",async()=>{
  const isolatedWorker=(await import("./worker_core.js?naif-diagnostic-success-test")).default;
  const originalFetch=globalThis.fetch;
  const originalNow=Date.now;
  const now=Date.parse("2026-11-29T12:05:30Z");
  Date.now=()=>now;
  const calls=[];
  globalThis.fetch=async(url)=>{
    const value=String(url);calls.push(value);
    if(value.endsWith("/usage")) return new Response(JSON.stringify({
      plan:"api_free",today:{remaining:1200,limit:1500},
      limits:{refresh:"minute",history:{hours:24,resolutions:["1"]},
        attribution_required:true}
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/rates?symbols=XAUUSD")) return new Response(JSON.stringify({
      items:[{code:"XAUUSD",buy:2650,sell:2651,currency:"USD",unit:"per ounce",
        updated_at:new Date(now-30000).toISOString(),stale:false}]
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/candles?symbol=XAUUSD")){
      const t=Math.floor(now/60000)*60-180;
      const bars=[0,1,2].map(i=>({t:t+i*60,
        buy:{open:2649+i,high:2651+i,low:2648+i,close:2650+i},
        sell:{open:2650+i,high:2652+i,low:2649+i,close:2651+i}}));
      bars.push({t:Math.floor(now/60000)*60,
        buy:{open:2652,high:2653,low:2651,close:2652},
        sell:{open:2653,high:2654,low:2652,close:2653}});
      return new Response(JSON.stringify({symbol:"XAUUSD",resolution:"1",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected URL "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/naif-diagnostic",{headers:{
        authorization:"Bearer "+"x".repeat(40)
      }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40),NAIF_KEY:"naif_free_test"});
    assert.equal(response.status,200);
    const body=await response.json();
    assert.equal(body.status,"PROBE_PASSED");
    assert.equal(body.rate.valid,true);
    assert.equal(body.candle_diagnostics.valid_completed,3);
    assert.equal(body.candle_diagnostics.open_bars_excluded,1);
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(calls.length,3);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("Naif diagnostic rejects stale quotes before requesting candles and never echoes the API key",async()=>{
  const isolatedWorker=(await import("./worker_core.js?naif-stale-rate-test")).default;
  const originalFetch=globalThis.fetch;
  const originalNow=Date.now;
  const now=Date.parse("2026-11-29T12:05:30Z");
  Date.now=()=>now;
  const calls=[];
  const secret="naif_private_test_key";
  globalThis.fetch=async url=>{
    const value=String(url);calls.push(value);
    if(value.endsWith("/usage")) return new Response(JSON.stringify({
      plan:"api_free",today:{remaining:1000,limit:1500},
      limits:{refresh:"minute",history:{hours:24,resolutions:["1"]},
        attribution_required:true}
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/rates?symbols=XAUUSD")) return new Response(JSON.stringify({
      items:[{code:"XAUUSD",buy:2650,sell:2651,currency:"USD",unit:"per ounce",
        updated_at:new Date(now-121000).toISOString(),stale:false}]
    }),{status:200,headers:{"content-type":"application/json"}});
    throw new Error("Candles must not be requested for a stale quote");
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/naif-diagnostic",{headers:{
        authorization:"Bearer "+"x".repeat(40)
      }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40),NAIF_KEY:secret});
    assert.equal(response.status,200);
    const body=await response.json();
    assert.equal(body.status,"UNCONFIRMED");
    assert.equal(body.reason,"RATE_FRESHNESS_OR_INSTRUMENT_VALIDATION_FAILED");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(calls.length,2);
    assert.equal(JSON.stringify(body).includes(secret),false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("Naif diagnostic rejects future-dated candles instead of treating them as the current open bar",async()=>{
  const isolatedWorker=(await import("./worker_core.js?naif-future-candle-test")).default;
  const originalFetch=globalThis.fetch;
  const originalNow=Date.now;
  const now=Date.parse("2026-11-29T12:05:30Z");
  Date.now=()=>now;
  const secret="naif_private_test_key";
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.endsWith("/usage")) return new Response(JSON.stringify({
      plan:"api_free",today:{remaining:1000,limit:1500},
      limits:{refresh:"minute",history:{hours:24,resolutions:["1"]},
        attribution_required:true}
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/rates?symbols=XAUUSD")) return new Response(JSON.stringify({
      items:[{code:"XAUUSD",buy:2650,sell:2651,currency:"USD",unit:"per ounce",
        updated_at:new Date(now-30000).toISOString(),stale:false}]
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/candles?symbol=XAUUSD")){
      const current=Math.floor(now/60000)*60;
      const bars=[0,1,2].map(i=>({t:current-180+i*60,
        buy:{open:2649+i,high:2651+i,low:2648+i,close:2650+i},
        sell:{open:2650+i,high:2652+i,low:2649+i,close:2651+i}}));
      bars.push({t:current+60,
        buy:{open:2652,high:2653,low:2651,close:2652},
        sell:{open:2653,high:2654,low:2652,close:2653}});
      return new Response(JSON.stringify({symbol:"XAUUSD",resolution:"1",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected URL "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/naif-diagnostic",{headers:{
        authorization:"Bearer "+"x".repeat(40)
      }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40),NAIF_KEY:secret});
    assert.equal(response.status,502);
    const body=await response.json();
    assert.equal(body.status,"UNAVAILABLE");
    assert.match(body.reason,/future-dated/);
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(JSON.stringify(body).includes(secret),false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("Naif diagnostic fails closed on malformed OHLC and does not enable signals",async()=>{
  const isolatedWorker=(await import("./worker_core.js?naif-invalid-ohlc-test")).default;
  const originalFetch=globalThis.fetch;
  const originalNow=Date.now;
  const now=Date.parse("2026-11-29T12:05:30Z");
  Date.now=()=>now;
  const secret="naif_private_test_key";
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.endsWith("/usage")) return new Response(JSON.stringify({
      plan:"api_free",today:{remaining:1000,limit:1500},
      limits:{refresh:"minute",history:{hours:24,resolutions:["1"]},
        attribution_required:true}
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/rates?symbols=XAUUSD")) return new Response(JSON.stringify({
      items:[{code:"XAUUSD",buy:2650,sell:2651,currency:"USD",unit:"per ounce",
        updated_at:new Date(now-30000).toISOString(),stale:false}]
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/candles?symbol=XAUUSD")){
      const t=Math.floor(now/60000)*60-180;
      const bars=[0,1,2].map(i=>({t:t+i*60,
        buy:{open:2649+i,high:2651+i,low:2648+i,close:2650+i},
        sell:{open:2650+i,high:2652+i,low:2649+i,close:2651+i}}));
      bars[1].buy.low=bars[1].buy.high+1;
      return new Response(JSON.stringify({symbol:"XAUUSD",resolution:"1",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected URL "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/naif-diagnostic",{headers:{
        authorization:"Bearer "+"x".repeat(40)
      }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40),NAIF_KEY:secret});
    assert.equal(response.status,502);
    const body=await response.json();
    assert.equal(body.status,"UNAVAILABLE");
    assert.match(body.reason,/OHLC validation failed/);
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(JSON.stringify(body).includes(secret),false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("internal candle endpoint requires a configured backend bearer token before provider access",async()=>{
  const isolatedWorker=(await import("./worker_core.js?internal-candle-auth-test")).default;
  const originalFetch=globalThis.fetch;
  let providerCalls=0;
  globalThis.fetch=async()=>{providerCalls++;throw new Error("Provider must not be called");};
  try{
    const url="https://unit.test/v1/internal/market/candles?symbol=xau&interval=60m";
    const missing=await isolatedWorker.fetch(new Request(url),{});
    assert.equal(missing.status,401);
    assert.equal((await missing.json()).status,"UNAUTHORIZED");
    const wrong=await isolatedWorker.fetch(new Request(url,{headers:{authorization:"Bearer "+"x".repeat(40)}}),
      {BACKEND_CANDLES_TOKEN:"y".repeat(40)});
    assert.equal(wrong.status,401);
    const shortSecret=await isolatedWorker.fetch(new Request(url,{headers:{authorization:"Bearer short"}}),
      {BACKEND_CANDLES_TOKEN:"short"});
    assert.equal(shortSecret.status,401);
    assert.equal(providerCalls,0,"unauthorized requests must not trigger provider calls");
  }finally{globalThis.fetch=originalFetch;}
});

test("internal candle endpoint never returns single-source candles to an authenticated backend",async()=>{
  const isolatedWorker=(await import("./worker_core.js?internal-candle-single-source-test")).default;
  const originalFetch=globalThis.fetch;
  const token="backend-test-secret-".padEnd(40,"x");
  globalThis.fetch=async url=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response("provider unavailable",{status:503});
    if(String(url).includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response("provider unavailable",{status:503});
    throw new Error("Unexpected provider URL "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/candles?symbol=xau&interval=60m",
      {headers:{authorization:"Bearer "+token}}),{BACKEND_CANDLES_TOKEN:token});
    const body=await response.json();
    assert.equal(response.status,502,JSON.stringify(body));
    assert.equal(body.status,"UNAVAILABLE");
    assert.deepEqual(body.candles,[]);
    assert.equal(body.analysis_ready,false);
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});

test("consensus diagnostic reports converged XAUS and BIQUOTE data for all required timeframes without exposing candles",async()=>{
  const isolatedWorker=(await import("./worker_core.js?consensus-diagnostic-success-test")).default;
  const originalFetch=globalThis.fetch,originalNow=Date.now;
  const fixedNow=Date.parse("2026-11-25T18:00:00Z");
  Date.now=()=>fixedNow;
  const token="consensus-diagnostic-success-token-".padEnd(40,"x");
  const calls=[];
  globalThis.fetch=async input=>{
    const url=new URL(input.url??String(input));
    calls.push(url.href);
    const providerInterval=url.searchParams.get("interval");
    const interval=providerInterval==="1h"?"60m":providerInterval;
    const intervalMs=({"15m":900000,"60m":3600000,"1d":86400000})[interval];
    const lastClosed=Math.floor(fixedNow/intervalMs)*intervalMs-intervalMs;
    const candles=Array.from({length:80},(_,i)=>{
      const close=2500+i*.1;
      return {timestamp:new Date(lastClosed-(79-i)*intervalMs).toISOString(),
        open:close-.05,high:close+.1,low:close-.1,close};
    });
    if(url.hostname==="xaus.com")
      // The published XAUS /chart contract guarantees OHLCV points, not data_state.
      return new Response(JSON.stringify({points:candles.map(c=>({t:Date.parse(c.timestamp)/1000,o:c.open,h:c.high,l:c.low,c:c.close}))}),{status:200});
    if(url.hostname==="biquote.io")
      return new Response(JSON.stringify(biquoteFixture(candles,interval)),{status:200});
    throw new Error("Unexpected provider URL "+url.href);
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/consensus-diagnostic",{
        headers:{authorization:"Bearer "+token}
      }),{BACKEND_CANDLES_TOKEN:token});
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.status,"CONVERGED",JSON.stringify(body));
    assert.equal(body.source_independence_verified,false);
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.deepEqual(body.intervals.map(item=>item.interval),["15m","60m","1d"]);
    for(const item of body.intervals){
      assert.equal(item.status,"LIVE",JSON.stringify(item));
      assert.equal(item.source_quality,"CONVERGED");
      assert.equal(item.analysis_ready,true);
      assert.equal(item.consensus.status,"CONVERGED");
      assert.equal(item.consensus.independence_status,"UNVERIFIED");
      assert.equal(item.consensus.independence_evidence,"NOT_ATTESTED");
      assert.equal(item.consensus.latest_timestamp_match,true);
      assert.ok(item.consensus.overlap_candles>=3);
      assert.equal(item.providers.length,2);
      assert.ok(item.providers.every(provider=>provider.request_status==="FULFILLED"));
      assert.equal("candles" in item,false);
      assert.equal("candles" in item.providers[0],false);
    }
    assert.equal(calls.length,6);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("consensus diagnostic reports converged XAUS and BIQUOTE data for all required intervals",async()=>{
  const isolatedWorker=(await import("./worker_core.js?consensus-diagnostic-converged-test")).default;
  const originalFetch=globalThis.fetch,originalNow=Date.now;
  const fixedNow=Date.parse("2026-11-25T18:00:00Z");
  Date.now=()=>fixedNow;
  const token="consensus-diagnostic-test-token-".padEnd(40,"x");
  const candlesByInterval={};
  for(const [interval,ms] of [["15m",900000],["60m",3600000],["1d",86400000]]){
    const lastClosed=Math.floor(fixedNow/ms)*ms-ms;
    candlesByInterval[interval]=Array.from({length:80},(_,i)=>{
      const close=2500+i*.2;
      return {timestamp:new Date(lastClosed-(79-i)*ms).toISOString(),
        open:close-.05,high:close+.15,low:close-.15,close};
    });
  }
  globalThis.fetch=async url=>{
    const parsed=new URL(String(url));
    const interval=parsed.searchParams.get("interval");
    const key=interval==="1h"?"60m":interval;
    const candles=candlesByInterval[key];
    if(!candles) throw new Error("Unexpected interval "+interval);
    if(parsed.hostname==="biquote.io")
      return new Response(JSON.stringify(biquoteFixture(candles,key)),{status:200});
    return new Response(JSON.stringify({data_state:{status:"fresh",
      as_of:new Date(fixedNow).toISOString(),age_seconds:1},
      points:candles.map(c=>({t:Date.parse(c.timestamp)/1000,
        o:c.open*1.0001,h:c.high*1.0001,l:c.low*1.0001,c:c.close*1.0001}))}),{status:200});
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/consensus-diagnostic",{
        headers:{authorization:"Bearer "+token}
      }),{BACKEND_CANDLES_TOKEN:token});
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.status,"CONVERGED");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.deepEqual(body.intervals.map(item=>item.interval),["15m","60m","1d"]);
    for(const item of body.intervals){
      assert.equal(item.status,"LIVE");
      assert.equal(item.source_quality,"CONVERGED");
      assert.equal(item.consensus.status,"CONVERGED");
      assert.equal(item.consensus.latest_timestamp_match,true);
      assert.ok(item.consensus.overlap_candles>=3);
      assert.ok(item.consensus.max_ohlc_spread_pct<=0.5);
      assert.deepEqual(item.providers.map(provider=>provider.provider),["XAUS","BIQUOTE"]);
    }
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("consensus diagnostic remains unconfirmed when one provider is unavailable",async()=>{
  const isolatedWorker=(await import("./worker_core.js?consensus-diagnostic-single-source-test")).default;
  const originalFetch=globalThis.fetch,originalNow=Date.now;
  const fixedNow=Date.parse("2026-11-25T18:00:00Z");
  Date.now=()=>fixedNow;
  const token="consensus-diagnostic-test-token-".padEnd(40,"x");
  const ms=3600000,lastClosed=Math.floor(fixedNow/ms)*ms-ms;
  const candles=Array.from({length:80},(_,i)=>{
    const close=2500+i*.2;
    return {timestamp:new Date(lastClosed-(79-i)*ms).toISOString(),
      open:close-.05,high:close+.15,low:close-.15,close};
  });
  globalThis.fetch=async url=>{
    const parsed=new URL(url.url??String(url));
    if(parsed.hostname==="biquote.io") return new Response("unavailable",{status:503});
    return new Response(JSON.stringify({data_state:{status:"fresh",as_of:new Date(fixedNow).toISOString(),age_seconds:1},points:candles.map(c=>({t:Date.parse(c.timestamp)/1000,o:c.open,h:c.high,l:c.low,c:c.close}))}),{status:200});
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/consensus-diagnostic?interval=60m",{
        headers:{authorization:"Bearer "+token}
      }),{BACKEND_CANDLES_TOKEN:token});
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.status,"UNCONFIRMED");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(body.intervals[0].status,"UNCONFIRMED");
    assert.equal(body.intervals[0].source_quality,"SINGLE_SOURCE");
    assert.deepEqual(body.intervals[0].providers.map(provider=>provider.provider),["XAUS","BIQUOTE"]);
    assert.equal(body.intervals[0].providers[1].request_status,"REJECTED");
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("consensus diagnostic is bearer protected and rejects unsupported intervals without provider access",async()=>{
  const isolatedWorker=(await import("./worker_core.js?consensus-diagnostic-auth-test")).default;
  const originalFetch=globalThis.fetch;
  let providerCalls=0;
  const token="consensus-diagnostic-test-token-".padEnd(40,"x");
  globalThis.fetch=async()=>{providerCalls++;throw new Error("Provider must not be called");};
  try{
    const url="https://unit.test/v1/internal/market/consensus-diagnostic";
    const missing=await isolatedWorker.fetch(new Request(url),{});
    assert.equal(missing.status,401);
    const invalid=await isolatedWorker.fetch(new Request(url+"?symbol=xau&interval=5m",{
      headers:{authorization:"Bearer "+token}
    }),{BACKEND_CANDLES_TOKEN:token});
    assert.equal(invalid.status,400);
    const duplicate=await isolatedWorker.fetch(new Request(url+"?interval=15m&interval=15m",{
      headers:{authorization:"Bearer "+token}
    }),{BACKEND_CANDLES_TOKEN:token});
    assert.equal(duplicate.status,400);
    assert.equal(providerCalls,0);
  }finally{globalThis.fetch=originalFetch;}
});

test("health endpoint responds", async () => {
  const response = await worker.fetch(new Request("https://unit.test/health"));
  assert.equal(response.status,200);
  assert.equal((await response.json()).status,"ok");
});

test("NerkhAra quotes are reference-only and XAUUSD prefers the separately validated XAUS spot", async () => {
  const isolatedWorker=(await import("./worker_core.js?nerkhara-reference-only-live-test")).default;
  const calls=[];
  globalThis.fetch = async (url,init={}) => {
    const value=String(url);calls.push(value);
    if(value.includes("nerkhara.com")) {
      assert.ok(init.signal instanceof AbortSignal,"NerkhAra quote requests must have a bounded timeout");
      assert.equal(init.signal.aborted,false);
    }
    if(value.includes("nerkhara.com")) return new Response(JSON.stringify({
      generated_utc:new Date().toISOString(),items:freshItems
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("xaus.com/api/v1/spot")) return new Response(JSON.stringify(xausSpotFixture()),{
      status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+value);
  };
  try {
    const response = await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const body = await response.json();
    assert.equal(response.status,200);
    assert.equal(body.quotes.length,8);
    assert.ok(body.quotes.filter(q=>q.source==="NerkhAra").every(q=>
      q.status==="REFERENCE"&&q.price>0&&q.market_data_role==="REFERENCE_ONLY"&&
      q.signal_eligible===false&&q.execution_enabled===false));
    const xau=body.quotes.find(q=>q.symbol==="XAUUSD");
    assert.equal(xau.status,"LIVE");
    assert.equal(xau.source,"XAUS");
    assert.equal(xau.market_data_role,"SPOT_REFERENCE");
    assert.equal(body.live_quotes,1);
    assert.equal(body.reference_quotes,7);
    assert.equal(body.status,"PARTIAL");
    assert.equal(calls.some(url=>url.includes("talasanj.info")),false);
    assert.equal(body.quotes.find(q=>q.symbol==="GOLD18").unit,"تومان");
    assert.equal(xau.unit,"USD/oz");
  } finally { globalThis.fetch = originalFetch; }
});

test("NerkhAra XAUUSD is never promoted to live when XAUS spot is stale or unavailable",async()=>{
  const isolatedWorker=(await import("./worker_core.js?nerkhara-xau-reference-only-test")).default;
  const stamp=new Date().toISOString();
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("nerkhara.com")) return new Response(JSON.stringify({
      generated_utc:stamp,items:freshItems
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("xaus.com/api/v1/spot")) {
      const stale=new Date(Date.now()-121000).toISOString();
      return new Response(JSON.stringify({...xausSpotFixture(stale),
        data_state:{status:"fresh",as_of:stale,age_seconds:121},updated_at:stale
      }),{status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected provider URL: "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const body=await response.json();
    const xau=body.quotes.find(q=>q.symbol==="XAUUSD");
    assert.equal(response.status,200);
    assert.equal(xau.status,"UNAVAILABLE");
    assert.equal(xau.price,null);
    assert.equal(xau.source,"NerkhAra");
    assert.equal(body.live_quotes,0);
    assert.equal(body.reference_quotes,7);
    assert.equal(body.status,"PARTIAL");
  }finally{globalThis.fetch=originalFetch;}
});

test("Iranian market quotes reject malformed, wrong-unit, stale and future-dated provider rows",async()=>{
  const isolatedWorker=(await import("./worker_core.js?iranian-quote-validation-boundaries")).default;
  const now=Date.now();
  const stamp=offset=>new Date(now+offset).toISOString();
  const rows=freshItems.map(row=>({...row}));
  rows[0]={...rows[0],price:"7200000"};
  rows[1]={...rows[1],unit:"USD"};
  rows[2]={...rows[2],updated_utc:stamp(-661_000)};
  rows[3]={...rows[3],updated_utc:stamp(31_000)};
  rows[4]={...rows[4],stale:true};
  globalThis.fetch=async url=>{
    if(String(url).includes("nerkhara.com")) return new Response(JSON.stringify({
      generated_utc:stamp(0),items:rows
    }),{status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const body=await response.json();
    assert.equal(response.status,200);
    const bySymbol=Object.fromEntries(body.quotes.map(quote=>[quote.symbol,quote]));
    assert.equal(bySymbol.GOLD18.status,"UNAVAILABLE");
    assert.equal(bySymbol.GOLD18.price,null);
    assert.equal(bySymbol.GOLD24.status,"UNAVAILABLE");
    for(const symbol of ["MESGHAL","COIN_EMAMI","COIN_HALF"]) assert.equal(bySymbol[symbol].status,"STALE");
    assert.equal(bySymbol.COIN_QUARTER.status,"REFERENCE");
    assert.equal(bySymbol.USD_IRT.status,"REFERENCE");
    assert.equal(bySymbol.XAUUSD.status,"UNAVAILABLE");
    assert.equal(body.status,"PARTIAL");
    assert.equal(body.live_quotes,0);
    assert.equal(body.reference_quotes,2);
  }finally{globalThis.fetch=originalFetch;}
});

test("Iranian quote rows with malformed or missing timestamps fail closed",async()=>{
  const isolatedWorker=(await import("./worker_core.js?iranian-quote-timestamp-boundaries")).default;
  const rows=freshItems.map(row=>({...row}));
  rows[0]={...rows[0],updated_utc:"not-a-timestamp"};
  delete rows[1].updated_utc;
  globalThis.fetch=async url=>{
    if(String(url).includes("nerkhara.com")) return new Response(JSON.stringify({
      generated_utc:new Date().toISOString(),items:rows
    }),{status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const body=await response.json();
    assert.equal(response.status,200);
    const bySymbol=Object.fromEntries(body.quotes.map(quote=>[quote.symbol,quote]));
    for(const symbol of ["GOLD18","GOLD24"]){
      assert.equal(bySymbol[symbol].status,"STALE");
      assert.equal(bySymbol[symbol].price,null);
      assert.equal(bySymbol[symbol].timestamp,null);
    }
    assert.equal(body.live_quotes,0);
    assert.equal(body.reference_quotes,5);
    assert.equal(body.status,"PARTIAL");
    assert.ok(body.quotes.every(quote=>quote.signal_eligible===false&&quote.execution_enabled===false));
  }finally{globalThis.fetch=originalFetch;}
});

test("gold 18k parity fails closed when Iranian inputs are reference-only",async()=>{
  const isolatedWorker=(await import("./worker_core.js?gold18-parity-diagnostic")).default;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("nerkhara.com")) return new Response(JSON.stringify({
      generated_utc:new Date().toISOString(),items:freshItems
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("xaus.com/api/v1/spot")) return new Response(JSON.stringify(xausSpotFixture()),{
      status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/gold18-parity"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.reason,"REQUIRED_LIVE_INPUT_MISSING");
    assert.ok(body.missing_inputs.includes("GOLD18"));
    assert.ok(body.missing_inputs.includes("USD_IRT"));
    assert.equal(body.inputs.GOLD18.status,"REFERENCE");
    assert.equal(body.inputs.XAUUSD.status,"LIVE");
  }finally{globalThis.fetch=originalFetch;}
});

test("gold 18k parity fails closed for reference-only and stale inputs",async()=>{
  const isolatedWorker=(await import("./worker_core.js?gold-parity-safety-gate")).default;
  const now=Date.now();
  let items=freshItems.map(row=>({...row}));
  globalThis.fetch=async()=>new Response(JSON.stringify({
    generated_utc:new Date(now).toISOString(),items
  }),{status:200,headers:{"content-type":"application/json"}});
  try{
    items=freshItems.map(row=>({...row,updated_utc:new Date(now).toISOString()}));
    items.find(row=>row.id==="usd").updated_utc=new Date(now-240_000).toISOString();
    let response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/gold18-parity"));
    let body=await response.json();
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.reason,"REQUIRED_LIVE_INPUT_MISSING");
    assert.ok(body.missing_inputs.includes("GOLD18"));
    assert.ok(body.missing_inputs.includes("USD_IRT"));
    items=freshItems.map(row=>({...row,updated_utc:new Date(now).toISOString()}));
    items.find(row=>row.id==="usd").stale=true;
    const staleWorker=(await import("./worker_core.js?gold-parity-stale-input-case")).default;
    response=await staleWorker.fetch(new Request("https://unit.test/v1/market/gold18-parity"));
    body=await response.json();
    assert.equal(body.status,"UNAVAILABLE");
    assert.ok(body.missing_inputs.includes("USD_IRT"));
  }finally{globalThis.fetch=originalFetch;}
});

test("XAUS fresh spot is used only as a validated XAU quote fallback when NerkhAra is unavailable",async()=>{
  const isolatedWorker=(await import("./worker_core.js?xaus-spot-fallback-test")).default;
  globalThis.fetch=async(url)=>{
    if(String(url).includes("nerkhara.com")) return new Response("provider unavailable",{status:503});
    if(String(url).includes("xaus.com/api/v1/spot")){
      const now=new Date().toISOString();
      return new Response(JSON.stringify({spot_usd_oz:4123.45,
        xau:{price:4123.45,currency:"USD",unit:"oz"},
        data_state:{status:"fresh",as_of:now,age_seconds:0},updated_at:now}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"PARTIAL");
    assert.equal(body.live_quotes,1);
    const xau=body.quotes.find(q=>q.symbol==="XAUUSD");
    assert.equal(xau.status,"LIVE");
    assert.equal(xau.source,"XAUS");
    assert.equal(xau.price,4123.45);
    assert.ok(body.quotes.filter(q=>q.symbol!=="XAUUSD").every(q=>q.status==="UNAVAILABLE"));
  }finally{globalThis.fetch=originalFetch;}
});

test("cached XAUS spot quote is downgraded immediately when its source freshness limit expires",async()=>{
  const isolatedWorker=(await import("./worker_core.js?cached-xaus-freshness-recheck")).default;
  const originalNow=Date.now;
  let now=originalNow();
  Date.now=()=>now;
  globalThis.fetch=async url=>{
    if(String(url).includes("nerkhara.com")) return new Response("provider unavailable",{status:503});
    if(String(url).includes("xaus.com/api/v1/spot")){
      const stamp=new Date(now-119_000).toISOString();
      return new Response(JSON.stringify({spot_usd_oz:4123.45,
        xau:{price:4123.45,currency:"USD",unit:"oz"},
        data_state:{status:"fresh",as_of:stamp,age_seconds:119},updated_at:stamp}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const first=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const firstBody=await first.json();
    const firstXau=firstBody.quotes.find(q=>q.symbol==="XAUUSD");
    assert.equal(firstXau.status,"LIVE");
    assert.equal(firstXau.price,4123.45);
    now+=2_000;
    const second=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const secondBody=await second.json();
    const secondXau=secondBody.quotes.find(q=>q.symbol==="XAUUSD");
    assert.equal(secondXau.status,"STALE");
    assert.equal(secondXau.price,null);
    assert.equal(secondBody.live_quotes,0);
    assert.equal(secondBody.status,"UNAVAILABLE");
    assert.ok(secondBody.freshness_checked_at);
  }finally{
    Date.now=originalNow;
    globalThis.fetch=originalFetch;
  }
});

test("XAUS spot fallback rejects missing or non-numeric freshness age metadata",async()=>{
  for(const age of [undefined,null,"0"]){
    const isolatedWorker=(await import("./worker_core.js?xaus-spot-invalid-age-"+String(age))).default;
    globalThis.fetch=async(url)=>{
      if(String(url).includes("nerkhara.com")) return new Response("provider unavailable",{status:503});
      if(String(url).includes("xaus.com/api/v1/spot")){
        const now=new Date().toISOString();
        const dataState={status:"fresh",as_of:now};
        if(age!==undefined) dataState.age_seconds=age;
        return new Response(JSON.stringify({spot_usd_oz:4123.45,
          xau:{price:4123.45,currency:"USD",unit:"oz"},
          data_state:dataState,updated_at:now}),
          {status:200,headers:{"content-type":"application/json"}});
      }
      throw new Error("Unexpected provider URL: "+url);
    };
    try{
      const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
      const body=await response.json();
      assert.equal(response.status,200);
      assert.equal(body.status,"UNAVAILABLE");
      assert.equal(body.live_quotes,0);
      assert.ok(body.quotes.every(q=>q.status==="UNAVAILABLE"));
    }finally{globalThis.fetch=originalFetch;}
  }
});

test("XAUS spot fallback requires explicit valid as-of timestamp",async()=>{
  for(const asOf of [undefined,"not-a-date",new Date(Date.now()+60_000).toISOString()]){
    const isolatedWorker=(await import("./worker_core.js?xaus-spot-invalid-asof-"+String(asOf))).default;
    globalThis.fetch=async(url)=>{
      if(String(url).includes("nerkhara.com")) return new Response("provider unavailable",{status:503});
      if(String(url).includes("xaus.com/api/v1/spot")){
        const now=new Date().toISOString();
        const dataState={status:"fresh",age_seconds:0};
        if(asOf!==undefined) dataState.as_of=asOf;
        return new Response(JSON.stringify({spot_usd_oz:4123.45,
          xau:{price:4123.45,currency:"USD",unit:"oz"},
          data_state:dataState,updated_at:now,price_as_of:now}),
          {status:200,headers:{"content-type":"application/json"}});
      }
      throw new Error("Unexpected provider URL: "+url);
    };
    try{
      const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
      const body=await response.json();
      assert.equal(response.status,200);
      assert.equal(body.status,"UNAVAILABLE");
      assert.equal(body.live_quotes,0);
      assert.ok(body.quotes.every(q=>q.status==="UNAVAILABLE"));
    }finally{globalThis.fetch=originalFetch;}
  }
});

test("XAUS spot fallback rejects ambiguous price and unit metadata",async()=>{
  const variants=[
    {spot_usd_oz:"4123.45",xau:{price:4123.45,currency:"USD",unit:"oz"}},
    {spot_usd_oz:4123.45,xau:{price:4123.45,currency:"EUR",unit:"oz"}},
    {spot_usd_oz:4123.45,xau:{price:4123.45,currency:"USD",unit:"gram"}}
  ];
  for(let index=0;index<variants.length;index++){
    const isolatedWorker=(await import("./worker_core.js?xaus-spot-invalid-fields-"+index)).default;
    globalThis.fetch=async(url)=>{
      if(String(url).includes("nerkhara.com")) return new Response("provider unavailable",{status:503});
      if(String(url).includes("xaus.com/api/v1/spot")){
        const now=new Date().toISOString();
        return new Response(JSON.stringify({...variants[index],
          data_state:{status:"fresh",as_of:now,age_seconds:0},updated_at:now}),
          {status:200,headers:{"content-type":"application/json"}});
      }
      throw new Error("Unexpected provider URL: "+url);
    };
    try{
      const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
      const body=await response.json();
      assert.equal(response.status,200);
      assert.equal(body.status,"UNAVAILABLE");
      assert.equal(body.live_quotes,0);
    }finally{globalThis.fetch=originalFetch;}
  }
});

test("XAUS spot fallback rejects stale or non-fresh source data",async()=>{
  const isolatedWorker=(await import("./worker_core.js?xaus-spot-stale-fallback-test")).default;
  globalThis.fetch=async(url)=>{
    if(String(url).includes("nerkhara.com")) return new Response("provider unavailable",{status:503});
    if(String(url).includes("xaus.com/api/v1/spot")){
      const stale=new Date(Date.now()-10*60*1000).toISOString();
      return new Response(JSON.stringify({spot_usd_oz:4123.45,
        xau:{price:4123.45,currency:"USD",unit:"oz"},
        data_state:{status:"stale",as_of:stale,age_seconds:600},updated_at:new Date().toISOString()}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.live_quotes,0);
    assert.ok(body.quotes.every(q=>q.status==="UNAVAILABLE"));
  }finally{globalThis.fetch=originalFetch;}
});

test("signal endpoint rejects missing OHLC history", async () => {
  const response=await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({})
  }));
  const body=await response.json();
  assert.equal(response.status,400);
  assert.equal(body.signal,"NO_TRADE");
  assert.equal(body.execution_enabled,false);
});

test("signal endpoint blocks stale candles", async () => {
  const candles=[];
  for(let i=0;i<80;i++){
    const close=200+i*0.1;
    candles.push({timestamp:new Date(Date.UTC(2020,0,1+i)).toISOString(),open:close,high:close+0.2,low:close-0.2,close});
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({candles,timeframe_minutes:60})
  }));
  const body=await response.json();
  assert.equal(response.status,200);
  assert.equal(body.signal,"NO_TRADE");
  assert.equal(body.data_status,"STALE");
  assert.equal(body.execution_enabled,false);
});

test("signal endpoint accepts regular XAUUSD weekend and maintenance closures but reports them", async () => {
  const originalNow=Date.now;
  const fixedNow=Date.parse("2026-11-25T18:00:00Z");
  Date.now=()=>fixedNow;
  const sessionTime=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",weekday:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
  const candles=[];
  let close=2500;
  for(let timestamp=fixedNow; candles.length<80; timestamp-=3600000){
    const parts=Object.fromEntries(sessionTime.formatToParts(new Date(timestamp)).map(part=>[part.type,part.value]));
    const hour=Number(parts.hour);
    const closed=parts.weekday==="Sat"||(parts.weekday==="Sun"&&hour<18)||
      (parts.weekday==="Fri"&&hour>=17)||
      (["Mon","Tue","Wed","Thu"].includes(parts.weekday)&&hour===17);
    if(closed) continue;
    const previous=close;
    close+=0.35;
    candles.push({timestamp:new Date(timestamp).toISOString(),open:previous,high:close+0.2,low:previous-0.2,close});
  }
  candles.reverse();
  try{
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
      method:"POST",headers:{"content-type":"application/json"},
      body:JSON.stringify({candles,timeframe_minutes:60})
    }));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.notEqual(body.data_status,"GAPPED",JSON.stringify(body));
    assert.equal(body.gap_diagnostics.classification,"EXPECTED_MARKET_CLOSURES_ONLY");
    assert.ok(body.gap_diagnostics.expected_closure_gap_count>0);
    assert.equal(body.gap_diagnostics.unexpected_gap_count,0);
    assert.equal(body.execution_enabled,false);
  }finally{Date.now=originalNow;}
});

test("signal endpoint splits mixed Friday-close and weekend gaps without hiding active-session loss", async () => {
  const originalNow=Date.now;
  Date.now=()=>Date.parse("2026-11-30T08:00:00Z");
  try{
    const candles=[];
    let close=3600;
    const beforeStart=Date.parse("2026-11-27T08:45:00Z");
    for(let i=0;i<44;i++){
      const previous=close;
      close+=i%2===0?0.4:-0.2;
      candles.push({timestamp:new Date(beforeStart+i*15*60*1000).toISOString(),
        open:previous,high:Math.max(previous,close)+0.1,low:Math.min(previous,close)-0.1,close});
    }
    const afterStart=Date.parse("2026-11-29T23:00:00Z");
    for(let i=0;i<36;i++){
      const previous=close;
      close+=i%2===0?0.4:-0.2;
      candles.push({timestamp:new Date(afterStart+i*15*60*1000).toISOString(),
        open:previous,high:Math.max(previous,close)+0.1,low:Math.min(previous,close)-0.1,close});
    }
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
      method:"POST",headers:{"content-type":"application/json"},
      body:JSON.stringify({candles,timeframe_minutes:15})
    }));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.data_status,"GAPPED");
    assert.equal(body.gap_diagnostics.expected_closure_missing_intervals,196,JSON.stringify(body.gap_diagnostics));
    assert.equal(body.gap_diagnostics.unexpected_missing_intervals,9,JSON.stringify(body.gap_diagnostics));
    assert.equal(body.gap_diagnostics.expected_closure_gap_count,1);
    assert.equal(body.gap_diagnostics.unexpected_gap_count,1);
    assert.equal(body.gap_diagnostics.gap_details[0].classification,"MIXED_EXPECTED_AND_UNEXPECTED");
    assert.equal(body.gap_diagnostics.gap_details[0].segments.length,2);
    assert.equal(body.execution_enabled,false);
  }finally{Date.now=originalNow;}
});

test("signal endpoint blocks fresh but gapped candle history", async () => {
  const originalNow=Date.now;
  Date.now=()=>Date.parse("2026-11-25T18:00:00Z");
  try{
    const candles=[];
    let close=100;
    for(let i=0;i<80;i++){
      const previous=close;
      close+=i%2===0?0.5:-0.3;
      if(i===79) close=previous+0.5;
      const candleIndex=i<40?i:i+1;
      candles.push({timestamp:new Date(Date.now()-(80-candleIndex)*3600000).toISOString(),
        open:previous,high:Math.max(previous,close)+0.2,low:Math.min(previous,close)-0.2,close});
    }
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
      method:"POST",headers:{"content-type":"application/json"},
      body:JSON.stringify({candles,timeframe_minutes:60})
    }));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.data_status,"GAPPED");
    assert.equal(body.gap_count,1);
    assert.equal(body.missing_intervals,1);
    assert.equal(body.execution_enabled,false);
  }finally{Date.now=originalNow;}
});

test("signal endpoint blocks non-integral candle intervals instead of tolerating partial gaps", async () => {
  const candles=[];
  let close=100;
  const base=Math.floor((Date.now()-3600000)/3600000)*3600000;
  for(let i=0;i<80;i++){
    const previous=close;
    close+=i%2===0?0.5:-0.3;
    const timestamp=base-(79-i)*3600000+(i>=40?30*60*1000:0);
    candles.push({timestamp:new Date(timestamp).toISOString(),
      open:previous,high:Math.max(previous,close)+0.2,low:Math.min(previous,close)-0.2,close});
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,timeframe_minutes:60})
  }));
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.signal,"NO_TRADE");
  assert.equal(body.data_status,"MISALIGNED");
  assert.equal(body.irregular_interval_count,1);
  assert.equal(body.execution_enabled,false);
});

test("signal endpoint computes a bounded technical confluence score from fresh candles", async () => {
  const candles=[];
  let close=100;
  for(let i=0;i<120;i++){
    const previous=close;
    close+=i%2===0?0.5:-0.3;
    if(i===119) close=previous+0.5;
    candles.push({timestamp:new Date(Date.now()-(119-i)*3600000).toISOString(),
      open:previous,high:Math.max(previous,close)+0.2,low:Math.min(previous,close)-0.2,close});
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({candles,timeframe_minutes:60})
  }));
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.signal,"BUY");
  assert.equal(body.confidence,100);
  assert.ok(body.entry>0&&body.stop_loss>0&&body.take_profit>body.entry);
  assert.equal(body.risk_reward_ratio,2);
  assert.equal(body.execution_enabled,false);
  assert.equal(body.confidence_type,"technical_confluence_score_not_probability");
});

test("signal quality gate blocks a strong confluence setup during excessive volatility",async()=>{
 const candles=[];let close=100;
 for(let i=0;i<120;i++){
  const previous=close;close+=i%2===0?0.5:-0.3;if(i===119)close=previous+0.5;
  const spike=i===119?20:0.2;
  candles.push({timestamp:new Date(Date.now()-(119-i)*3600000).toISOString(),
   open:previous,high:Math.max(previous,close)+spike,low:Math.min(previous,close)-spike,close});
 }
 const response=await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
  method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({candles,timeframe_minutes:60})
 }));
 const body=await response.json();
 assert.equal(response.status,200,JSON.stringify(body));
 assert.equal(body.proposed_signal,"BUY");
 assert.equal(body.signal,"NO_TRADE");
 assert.equal(body.confidence,0);
 assert.equal(body.signal_quality.blocked_by_regime,true);
 assert.equal(body.market_regime.status,"HIGH_VOLATILITY");
 assert.equal(body.execution_enabled,false);
});

test("signal endpoint fails closed", async () => {
  const response = await worker.fetch(new Request("https://unit.test/v1/signals/evaluate",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({})
  }));
  const body = await response.json();
  assert.equal(body.signal,"NO_TRADE");
  assert.equal(body.execution_enabled,false);
});

test("risk policy disables execution and caps risk", async () => {
  const policy = await (await worker.fetch(new Request("https://unit.test/v1/risk/policy"))).json();
  assert.equal(policy.execution_enabled,false);
  assert.equal(policy.default_risk_per_trade,0.01);
});


test("position sizing rejects numeric overflow and underflow", async () => {
  const response = await worker.fetch(new Request("https://unit.test/v1/risk/position-size", {
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({
      equity:1e100,entry:1e-200,stop_loss:2e-200,
      contract_value_per_price_unit:1e-100
    })
  }));
  assert.equal(response.status,400);
  assert.match((await response.json()).error,/overflow or underflow/i);
});

test("position sizing blocks daily loss limit", async () => {
  const response = await worker.fetch(new Request("https://unit.test/v1/risk/position-size",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({equity:100000,entry:100,stop_loss:95,contract_value_per_price_unit:1,daily_loss_fraction:0.03})
  }));
  const body = await response.json();
  assert.equal(body.allowed,false);
  assert.equal(body.lots,0);
  assert.equal(body.sizing_status,"ESTIMATE_ONLY");
  assert.equal(body.order_authorized,false);
  assert.equal(body.execution_enabled,false);
});


test("position sizing blocks drawdown at eight percent and remains estimate-only below limits", async () => {
  const call=async payload=>(await worker.fetch(new Request("https://unit.test/v1/risk/position-size",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(payload)
  })));
  const base={equity:100000,entry:100,stop_loss:95,contract_value_per_price_unit:1};
  const below=await call({...base,daily_loss_fraction:0.0299,drawdown_fraction:0.0799});
  const belowBody=await below.json();
  assert.equal(below.status,200);
  assert.equal(belowBody.allowed,true);
  assert.equal(belowBody.order_authorized,false);
  assert.equal(belowBody.execution_enabled,false);
  const atDrawdown=await call({...base,drawdown_fraction:0.08});
  const drawdownBody=await atDrawdown.json();
  assert.equal(atDrawdown.status,200);
  assert.equal(drawdownBody.allowed,false);
  assert.equal(drawdownBody.lots,0);
  assert.equal(drawdownBody.order_authorized,false);
  assert.equal(drawdownBody.execution_enabled,false);
  const aboveDaily=await call({...base,daily_loss_fraction:0.030001});
  const dailyBody=await aboveDaily.json();
  assert.equal(dailyBody.allowed,false);
  assert.equal(dailyBody.lots,0);
  assert.equal(dailyBody.order_authorized,false);
});


test("daily history endpoint proxies and labels daily mean data", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({
    id:"gold-18k",
    data:[{date:"2026-11-23",price:27000000},{date:"2026-11-22",price:26800000}]
  }),{status:200,headers:{"content-type":"application/json"}});
  try {
    const response = await worker.fetch(new Request("https://unit.test/v1/market/history?symbol=gold-18k"));
    const body = await response.json();
    assert.equal(response.status,200);
    assert.equal(body.symbol,"gold-18k");
    assert.equal(body.granularity,"1d");
    assert.equal(body.value_type,"daily_mean");
    assert.equal(body.series.data.length,2);
  } finally { globalThis.fetch = originalFetch; }
});

test("history endpoint rejects symbols outside the allowlist", async () => {
  const response = await worker.fetch(new Request("https://unit.test/v1/market/history?symbol=../../secrets"));
  assert.equal(response.status,400);
});



test("live OHLC backtest runs from the verified XAUS feed without manual candle upload", async () => {
  const originalFetch=globalThis.fetch;
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:120},(_,i)=>{
    const close=i<55?3100-i*2:i<90?2990+(i-55)*5:3165-(i-90)*4;
    return {timestamp:new Date(lastClosed-(119-i)*intervalMs).toISOString(),
      open:close,high:close+3,low:close-3,close};
  });
  let requested="";
  globalThis.fetch=async url=>{
    requested=String(url);
    return new Response(JSON.stringify(xausChartFixture(candles)),
      {status:200,headers:{"content-type":"application/json"}});
  };
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover/live?symbol=xau&interval=60m"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.match(requested,/xaus\.com\/api\/v1\/chart/);
    assert.equal(body.market_provider,"XAUS");
    assert.equal(body.market_data_status,"LIVE",JSON.stringify(body));
    assert.equal(body.market_interval,"60m");
    assert.equal(body.candle_count,120);
    assert.ok("net_return_pct" in body && "max_drawdown_pct" in body);
    assert.equal(body.cost_model.fee_bps_per_side,10);
    assert.equal(body.cost_model.slippage_bps_per_side,5);
    assert.equal(body.execution_enabled,undefined);
    assert.ok(body.warning.startsWith("Research only"));
  } finally { globalThis.fetch=originalFetch; }
});

test("live OHLC backtest fails closed when the provider is unavailable", async () => {
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response("provider unavailable",{status:503});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover/live?symbol=xau&interval=60m"));
    const body=await response.json();
    assert.equal(response.status,502);
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.execution_enabled,false);
  } finally { globalThis.fetch=originalFetch; }
});

test("EMA backtest returns cost-aware metrics from valid OHLC candles", async () => {
  const candles = [];
  for (let i=0;i<150;i++) {
    const close = i<70 ? 3100-i*2 : i<110 ? 2960+(i-70)*5 : 3160-(i-110)*5;
    candles.push({
      timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),
      open:close,high:close+3,low:close-3,close
    });
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles})
  }));
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.strategy,"EMA20/EMA50 long-only crossover");
  assert.ok(body.closed_trades>=1);
  assert.equal(body.cost_model.fee_bps_per_side,10);
  assert.equal(body.cost_model.slippage_bps_per_side,5);
  assert.equal(body.cost_model.spread_bps_full,6,"unspecified spread must use a conservative non-zero estimate");
  assert.ok("max_drawdown_pct" in body);
  assert.ok(body.drawdown_diagnostics);
  assert.ok(body.streak_diagnostics);
  assert.ok(body.streak_diagnostics.winning_trades+body.streak_diagnostics.losing_trades<=body.closed_trades);
  assert.ok(body.streak_diagnostics.longest_consecutive_losses>=0);
  assert.ok(body.streak_diagnostics.current_consecutive_losses<=body.streak_diagnostics.longest_consecutive_losses);
  assert.ok(Number.isFinite(body.streak_diagnostics.worst_consecutive_loss_run_pnl));
  assert.ok(Number.isFinite(body.drawdown_diagnostics.ulcer_index_pct));
  assert.ok(body.drawdown_diagnostics.longest_underwater_candles>=0);
  assert.ok(body.drawdown_diagnostics.underwater_candle_share_pct>=0&&body.drawdown_diagnostics.underwater_candle_share_pct<=100);
  assert.equal(typeof body.drawdown_diagnostics.max_drawdown_recovered,"boolean");
  assert.equal(body.drawdown_diagnostics.max_drawdown_recovered,
    body.drawdown_diagnostics.max_drawdown_recovery_at!==null);
  if(body.drawdown_diagnostics.max_drawdown_recovered)
    assert.ok(body.drawdown_diagnostics.max_drawdown_recovery_candles>=0);
  else assert.equal(body.drawdown_diagnostics.max_drawdown_recovery_candles,null);
  assert.equal(body.equity_curve.length,candles.length,"equity must be marked to market on every candle");
  assert.ok(body.equity_curve.every(point=>Number.isFinite(point.equity) && point.equity>0));
  assert.ok(body.warning.startsWith("Research only"));
});

test("ATR risk backtest sizes positions to at most one percent and returns conservative stop diagnostics", async () => {
  const candles=[];
  for(let i=0;i<180;i++){
    const close=i<70?3100-i*2:i<115?2960+(i-70)*5:3185-(i-115)*4;
    candles.push({timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),
      open:close,high:close+4,low:close-4,close});
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/atr-risk",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,starting_capital:10000,risk_fraction:0.01,
      atr_period:14,atr_stop_multiple:2,reward_risk_multiple:1.5})
  }));
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.strategy,"EMA crossover with ATR stop and fixed fractional risk");
  assert.equal(body.risk_model.method,"fixed_fractional");
  assert.equal(body.risk_model.risk_fraction,0.01);
  assert.match(body.drawdown_method,/intrabar low/i);
  assert.equal(body.execution_enabled,undefined);
  assert.ok(body.equity_curve.every(point=>Number.isFinite(point.equity)&&point.equity>0));
  for(const trade of body.trades){
    const entryIndex=body.equity_curve.findIndex(point=>point.timestamp===trade.entry_time);
    assert.ok(entryIndex>=1,"entry must be aligned with the next candle open");
    const priorEquity=body.equity_curve[entryIndex-1].equity;
    assert.ok(trade.initial_risk_amount<=priorEquity*0.0101,
      "estimated loss at stop, including exit costs, must not exceed the 1% risk budget");
    assert.ok(trade.stop_price<trade.entry_price);
    assert.ok(trade.target_price>trade.entry_price);
    assert.ok(["STOP_LOSS","STOP_LOSS_GAP","STOP_LOSS_BOTH_LEVELS_TOUCHED",
      "TAKE_PROFIT","TAKE_PROFIT_GAP","EMA_BEARISH_CROSS","END_OF_TEST"].includes(trade.exit_reason));
  }
  assert.equal(body.open_position,false);
  assert.ok(body.warning.startsWith("Research only"));
});

test("EMA and ATR strategies compare on identical candles, capital and costs", async () => {
  const candles=[];
  for(let i=0;i<180;i++){
    const close=i<70?3100-i*2:i<115?2960+(i-70)*5:3185-(i-115)*4;
    candles.push({timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),
      open:close,high:close+4,low:close-4,close});
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/strategy-comparison",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,timeframe_minutes:1440,starting_capital:10000,
      fee_bps:12,slippage_bps:7,spread_bps:4,fast_period:20,slow_period:50,
      atr_period:14,atr_stop_multiple:2,reward_risk_multiple:1.5,risk_fraction:0.01})
  }));
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.status,"COMPLETED");
  assert.equal(body.same_sample,true);
  assert.equal(body.candle_count,candles.length);
  assert.equal(body.assumptions.starting_capital,10000);
  assert.equal(body.assumptions.fee_bps_per_side,12);
  assert.equal(body.assumptions.slippage_bps_per_side,7);
  assert.equal(body.assumptions.spread_bps_full,4);
  assert.equal(body.assumptions.atr_risk_fraction,0.01);
  for(const key of ["ema_crossover","atr_fixed_risk"]){
    const m=body.models[key].metrics;
    assert.equal(m.starting_capital,10000);
    assert.ok(Number.isFinite(m.final_equity)&&m.final_equity>0);
    assert.ok(Number.isFinite(m.net_return_pct));
    assert.ok(Number.isFinite(m.max_drawdown_pct));
    assert.ok(m.closed_trades>=0);
  }
  assert.ok(Number.isFinite(body.difference_atr_minus_ema.net_return_pct));
  assert.ok(Number.isFinite(body.difference_atr_minus_ema.max_drawdown_pct));
  assert.equal(body.execution_enabled,false);
  assert.match(body.interpretation_note,/same candles/i);
});

test("EMA versus ATR out-of-sample comparison excludes training P&L and reports regime diagnostics", async () => {
  const candles=[];
  for(let i=0;i<300;i++){
    const trend=i<100?-0.8:i<190?1.1:-0.25;
    const close=3200+i*trend+Math.sin(i/4)*9;
    candles.push({timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),
      open:close,high:close+5,low:close-5,close});
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/strategy-comparison/oos",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,timeframe_minutes:1440,starting_capital:10000,
      fee_bps:10,slippage_bps:5,spread_bps:2,fast_period:20,slow_period:50,
      atr_period:14,atr_stop_multiple:2,reward_risk_multiple:1.5,risk_fraction:0.01})
  }));
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.evaluation,"CHRONOLOGICAL_HOLDOUT");
  assert.equal(body.same_out_of_sample_window,true);
  assert.equal(body.training_candles,210);
  assert.equal(body.test_candles,90);
  assert.equal(body.assumptions.parameters_fixed_before_test,true);
  assert.equal(body.out_of_sample_start,candles[210].timestamp);
  for(const key of ["ema_crossover","atr_fixed_risk"]){
    const model=body.models[key];
    const m=model.metrics;
    assert.equal(m.starting_capital,10000);
    assert.ok(Number.isFinite(m.final_equity)&&m.final_equity>0);
    assert.ok(Number.isFinite(m.net_return_pct));
    assert.ok(Number.isFinite(m.max_drawdown_pct));
    assert.ok(["DESCRIPTIVE_SAMPLE","INSUFFICIENT_SAMPLE"].includes(m.sample_status));
    assert.ok(Array.isArray(model.regime_diagnostics.buckets));
    assert.equal(model.regime_diagnostics.buckets.reduce((sum,bucket)=>sum+bucket.bars,0),90);
  }
  assert.equal(body.execution_enabled,false);
  assert.match(body.methodology_note,/first 70% is indicator warm-up only/i);
  const unsorted=[...candles].reverse();
  const invalid=await worker.fetch(new Request("https://unit.test/v1/backtest/strategy-comparison/oos",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles:unsorted,timeframe_minutes:1440})
  }));
  assert.equal(invalid.status,400);
});

test("OOS regime label for the first test fill excludes that candle's future OHLC",async()=>{
  const candles=Array.from({length:300},(_,i)=>{
    const trend=i<100?-.8:i<190?1.1:-.25;
    const close=3200+i*trend+Math.sin(i/4)*9;
    return {timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),
      open:close,high:close+5,low:close-5,close};
  });
  const call=async rows=>(await worker.fetch(new Request("https://unit.test/v1/backtest/strategy-comparison/oos",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles:rows,timeframe_minutes:1440})
  }))).json();
  const baseline=await call(candles);
  const split=Math.floor(candles.length*.70);
  const changed=[...candles];
  const first=changed[split];
  const extreme=first.close*1.12;
  changed[split]={...first,close:extreme,high:Math.max(first.open,extreme)+5,low:Math.min(first.open,extreme)-5};
  const modified=await call(changed);
  assert.equal(baseline.evaluation,"CHRONOLOGICAL_HOLDOUT");
  assert.equal(modified.evaluation,"CHRONOLOGICAL_HOLDOUT");
  for(const key of ["ema_crossover","atr_fixed_risk"]){
    assert.equal(baseline.models[key].regime_diagnostics.first_bar_regime,
      modified.models[key].regime_diagnostics.first_bar_regime);
  }
  assert.equal(baseline.execution_enabled,false);
  assert.equal(modified.execution_enabled,false);
});

test("ATR risk backtest rejects risk above one percent and irregular history", async () => {
  const candles=Array.from({length:100},(_,i)=>{
    const close=3000+Math.sin(i/5)*20+i*0.2;
    return {timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),open:close,high:close+3,low:close-3,close};
  });
  const call=async payload=>worker.fetch(new Request("https://unit.test/v1/backtest/atr-risk",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(payload)
  }));
  const tooMuch=await call({candles,risk_fraction:0.0101});
  assert.equal(tooMuch.status,400);
  const gap=candles.map(x=>({...x}));
  for(let i=50;i<gap.length;i++) gap[i].timestamp=new Date(Date.parse(gap[i].timestamp)+86400000).toISOString();
  const irregular=await call({candles:gap});
  assert.equal(irregular.status,400);
  assert.match((await irregular.json()).error,/gapped/i);
});

test("EMA backtest applies half-spread on each side and reports the full spread", async () => {
  const candles=[];
  for(let i=0;i<150;i++){
    const close=i<70?3100-i*2:i<110?2960+(i-70)*5:3160-(i-110)*5;
    candles.push({timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),open:close,high:close+3,low:close-3,close});
  }
  async function run(spread_bps){
    const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover",{
      method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({candles,spread_bps})
    }));
    assert.equal(response.status,200);
    return response.json();
  }
  const zero=await run(0),wide=await run(20);
  assert.equal(wide.cost_model.spread_bps_full,20);
  assert.equal(wide.cost_model.spread_bps_per_side,10);
  assert.ok(wide.final_equity<zero.final_equity,"wider spread must not improve long-only backtest equity");
});

test("EMA backtest rejects invalid spread assumptions", async () => {
  const candles=Array.from({length:80},(_,i)=>({timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),open:3000+i,high:3002+i,low:2998+i,close:3000+i}));
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({candles,spread_bps:-1})
  }));
  assert.equal(response.status,400);
  const body=await response.json();
  assert.match(body.error,/spread/i);
});

test("EMA backtest accepts validated strategy periods and reports the selected parameters", async () => {
  const candles=[];
  for(let i=0;i<100;i++){
    const close=i<45?3100-i*2:i<75?3010+(i-45)*4:3130-(i-75)*3;
    candles.push({timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),open:close,high:close+2,low:close-2,close});
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,fast_period:9,slow_period:21})
  }));
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.fast_period,9);
  assert.equal(body.slow_period,21);
  assert.equal(body.strategy,"EMA9/EMA21 long-only crossover");
});

test("live comparison evaluates fixed EMA pairs across all supported real intervals", async () => {
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const interval=new URL(String(url)).searchParams.get("interval");
    const intervalMs=({"15m":900000,"30m":1800000,"60m":3600000,"1d":86400000})[interval];
    const count=interval==="1d"?80:120;
    const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
    const candles=Array.from({length:count},(_,i)=>{
      const close=3100+(i<40?-i*1.5:i*0.7);
      return {timestamp:new Date(lastClosed-(count-1-i)*intervalMs).toISOString(),
        open:close-0.2,high:close+1,low:close-1,close};
    });
    return new Response(JSON.stringify(xausChartFixture(candles)),{status:200,headers:{"content-type":"application/json"}});
  };
  try{
    const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover/compare?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.deepEqual(body.intervals.map(x=>x.interval),["15m","30m","60m","1d"]);
    assert.ok(body.intervals.every(x=>x.status==="LIVE"));
    assert.ok(body.intervals.every(x=>x.results.length===3));
    assert.deepEqual(body.strategies.map(x=>[x.fast_period,x.slow_period]),[[9,21],[12,26],[20,50]]);
    assert.equal(body.execution_enabled,undefined);
    assert.ok(body.warning.includes("do not predict future results"));
  }finally{globalThis.fetch=originalFetch;}
});

test("EMA backtest rejects arithmetic overflow instead of returning corrupt metrics", async () => {
  const candles = [];
  for (let i=0;i<80;i++) {
    const close = i<55 ? 1 : i<=56 ? 5 : 1e100;
    candles.push({
      timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),
      open:close,high:close*1.001,low:close*0.99,close
    });
  }
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,starting_capital:1e308})
  }));
  const body=await response.json();
  assert.equal(response.status,400);
  assert.match(body.error,/numeric range/i);
});

test("EMA backtest rejects out-of-order candles instead of silently sorting source history", async () => {
  const candles=Array.from({length:80},(_,i)=>({timestamp:new Date(Date.UTC(2025,0,1+i)).toISOString(),
    open:3000+i,high:3002+i,low:2998+i,close:3000+i}));
  [candles[20],candles[21]]=[candles[21],candles[20]];
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({candles})
  }));
  assert.equal(response.status,400);
  assert.match((await response.json()).error,/strictly increasing|out-of-order/i);
});

test("EMA backtest rejects incomplete or invalid OHLC input", async () => {
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles:[]})
  }));
  assert.equal(response.status,400);
  assert.ok((await response.json()).error);
});

test("Telegram webhook rejects requests without the secret header", async () => {
  const response = await worker.fetch(new Request("https://unit.test/telegram/webhook", {
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({message:{chat:{id:1},text:"/start"}})
  }), {BOT_TOKEN:"test-token",TELEGRAM_WEBHOOK_SECRET:"expected-secret"});
  assert.equal(response.status,401);
});

test("Telegram webhook reports missing configuration without exposing secrets", async () => {
  const response = await worker.fetch(new Request("https://unit.test/telegram/webhook", {
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({})
  }), {});
  assert.equal(response.status,503);
});


function xausChartFixture(candles) {
  return {data_state:{status:"fresh",as_of:new Date().toISOString(),source:"upstream",age_seconds:1},
    points:candles.map(c=>({t:Math.floor(Date.parse(c.timestamp)/1000),
      o:c.open,h:c.high,l:c.low,c:c.close,v:null}))};
}

function biquoteFixture(candles, interval) {
  const providerInterval=interval==="60m"?"1h":interval;
  return {symbol:"XAUUSD",interval:providerInterval,
    bars:candles.map(c=>({openTime:c.timestamp,open:c.open,high:c.high,low:c.low,close:c.close,isOpen:false}))};
}

test("OHLC endpoint accepts the published XAUS chart contract without optional freshness metadata", async () => {
  const intervalMs=3600000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:80},(_,i)=>{const close=2600+i*.1;return {timestamp:new Date(lastClosed-(79-i)*intervalMs).toISOString(),open:close,high:close+1,low:close-1,close};});
  const payload=xausChartFixture(candles);delete payload.data_state;
  globalThis.fetch=async()=>new Response(JSON.stringify(payload),{status:200});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=60m"));
    const body=await response.json();assert.equal(response.status,200);
    assert.equal(body.status,"LIVE");
    assert.ok(Array.isArray(body.candles));
    assert.ok(body.candles.length>=60);
  } finally {globalThis.fetch=originalFetch;}
});

test("OHLC endpoint rejects an explicitly stale XAUS chart state", async () => {
  const intervalMs=3600000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:80},(_,i)=>{const close=2600+i*.1;return {timestamp:new Date(lastClosed-(79-i)*intervalMs).toISOString(),open:close,high:close+1,low:close-1,close};});
  const payload=xausChartFixture(candles);
  payload.data_state.status="stale";
  globalThis.fetch=async()=>new Response(JSON.stringify(payload),{status:200});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=60m"));
    const body=await response.json();assert.equal(response.status,502);
    assert.match(body.error,/XAUS OHLC provider data state is stale/i);assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;}
});

test("OHLC feed rejects duplicate completed candle timestamps", async () => {
  const intervalMs=3600000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:80},(_,i)=>{const close=2600+i*.1;return {timestamp:new Date(lastClosed-(79-i)*intervalMs).toISOString(),open:close,high:close+1,low:close-1,close};});
  candles[40]={...candles[39]};
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=60m"));
    const body=await response.json();assert.equal(response.status,502);assert.match(body.error,/duplicate candle timestamps/i);
  } finally {globalThis.fetch=originalFetch;}
});

test("OHLC endpoint reports missing intervals without fabricating candles", async () => {
  const originalNow=Date.now;
  const intervalMs=3600000;
  // Pin the fixture to Wednesday 13:00 New York (18:00 UTC in standard time)
  // so its missing bar is deterministic and inside the published spot-gold session.
  Date.now=()=>Date.parse("2026-11-25T18:00:00Z");
  const lastClosed=Date.parse("2026-11-25T17:00:00Z");
  const candles=Array.from({length:80},(_,i)=>{const close=2600+i*.1;return {timestamp:new Date(lastClosed-(79-i)*intervalMs).toISOString(),open:close,high:close+1,low:close-1,close};});
  const gapIndex=40;
  const missingAt=Date.parse(candles[gapIndex].timestamp);
  assert.equal(new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",weekday:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).format(new Date(missingAt)).startsWith("Mon"),true,
    "fixture must remove a Monday candle during an open XAU session");
  candles.splice(gapIndex,1);
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=60m"));
    const body=await response.json();assert.equal(response.status,200,JSON.stringify(body));assert.equal(body.data_quality.status,"GAPS_DETECTED");
    assert.equal(body.data_quality.missing_intervals,1);assert.equal(body.candles.length,79);assert.equal(body.analysis_ready,false,"unexpected gaps must block analysis readiness");
  } finally {globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("global gold candle endpoint returns only completed validated OHLC candles", async () => {
  const originalFetch=globalThis.fetch;
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:80},(_,i)=>{
    const close=2600+i*0.2;
    return {timestamp:new Date(lastClosed-(79-i)*intervalMs).toISOString(),
      open:close-0.05,high:close+0.3,low:close-0.2,close};
  });
  let requested="";
  globalThis.fetch=async url=>{
    requested=String(url);
    return new Response(JSON.stringify(xausChartFixture(candles)),{status:200,headers:{"content-type":"application/json"}});
  };
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=60m"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.match(requested,/xaus.com\/api\/v1\/chart\?symbol=xau/);
    assert.equal(body.provider,"XAUS");
    assert.equal(body.provider_symbol,"xau");
    assert.equal(body.status,"LIVE");
    assert.equal(body.candles.length,80);
    assert.equal(body.candles.at(-1).timestamp,candles.at(-1).timestamp);
    assert.equal(body.candles.at(-1).close,candles.at(-1).close);
  } finally { globalThis.fetch=originalFetch; }
});

test("global gold candle endpoint rejects timestamps misaligned to declared interval", async () => {
  const originalFetch=globalThis.fetch;
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:80},(_,i)=>{
    const close=2600+i;
    return {timestamp:new Date(lastClosed-(79-i)*intervalMs+(i===79?1000:0)).toISOString(),
      open:close,high:close+1,low:close-1,close};
  });
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200,headers:{"content-type":"application/json"}});
  try{
    const response=await worker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=60m"));
    const body=await response.json();
    assert.equal(response.status,502);
    assert.equal(body.status,"UNAVAILABLE");
    assert.deepEqual(body.candles,[]);
    assert.match(body.error,/not aligned/i);
  }finally{globalThis.fetch=originalFetch;}
});

test("misaligned XAUS diagnostics include optional Yahoo timezone metadata without normalizing timestamps", async () => {
  const originalFetch=globalThis.fetch;
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:80},(_,i)=>{
    const close=2600+i;
    return {timestamp:new Date(lastClosed-(79-i)*intervalMs+(i===79?1000:0)).toISOString(),
      open:close,high:close+1,low:close-1,close};
  });
  const payload=xausChartFixture(candles);
  payload.meta={symbol:"XAUUSD",exchangeTimezoneName:"America/New_York",
    timezone:"EDT",gmtoffset:-14400,dataGranularity:"1h",range:"3mo"};
  globalThis.fetch=async()=>new Response(JSON.stringify(payload),{status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=60m"));
    const body=await response.json();
    assert.equal(response.status,502);
    assert.equal(body.status,"UNAVAILABLE");
    assert.deepEqual(body.candles,[]);
    assert.match(body.error,/exchange_timezone_name/);
    assert.ok(body.error.includes("\"exchange_timezone_name\":\"America/New_York\""));
    assert.match(body.error,/gmtoffset/);
  } finally { globalThis.fetch=originalFetch; }
});

test("global gold candle endpoint rejects stale upstream OHLC data", async () => {
  const originalFetch=globalThis.fetch;
  const old=Date.now()-24*3600000;
  const candles=Array.from({length:80},(_,i)=>{
    const close=2600+i;
    return {timestamp:new Date(old-(79-i)*3600000).toISOString(),open:close,high:close+1,low:close-1,close};
  });
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=60m"));
    const body=await response.json();
    assert.equal(response.status,502);
    assert.equal(body.status,"UNAVAILABLE");
    assert.deepEqual(body.candles,[]);
  } finally { globalThis.fetch=originalFetch; }
});

test("latest signal endpoint evaluates real provider OHLC and never enables execution", async () => {
  const originalFetch=globalThis.fetch;
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  let close=2600;
  const candles=Array.from({length:120},(_,i)=>{
    const previous=close;
    close+=i%2===0?0.5:-0.3;
    if(i===119) close=previous+0.5;
    return {timestamp:new Date(lastClosed-(119-i)*intervalMs).toISOString(),
      open:previous,high:Math.max(previous,close)+0.2,low:Math.min(previous,close)-0.2,close};
  });
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/latest?symbol=xau&interval=60m"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.data_status,"UNVERIFIED");
    assert.equal(body.signal_eligible,false);
    assert.match(body.reason,/attested independent upstream provenance/i);
    assert.equal(body.execution_enabled,false);
  } finally { globalThis.fetch=originalFetch; }
});

test("latest signal endpoint fails closed when the provider is unavailable", async () => {
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response("provider down",{status:503});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/latest?symbol=xau&interval=60m"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.confidence,0);
    assert.equal(body.data_status,"UNAVAILABLE");
    assert.equal(body.execution_enabled,false);
  } finally { globalThis.fetch=originalFetch; }
});


test("multi-timeframe endpoint requires 15m, 60m, daily trend and temporally stable confirmation", async () => {
  const originalFetch=globalThis.fetch;
  let fakeNow=Date.now();
  const store=new Map();
  const kv={
    async put(key,value,options){store.set(key,{value:JSON.parse(value),options});},
    async list({prefix,limit}){return {keys:[...store.keys()].filter(k=>k.startsWith(prefix)).slice(0,limit).map(name=>({name}))};},
    async get(key){return store.get(key)?.value??null;}
  };
  const env={SIGNAL_HISTORY:kv,__signalClock:()=>fakeNow,OHLC_PROVIDER_INDEPENDENCE_VERIFIED:"true"};
  const candlesByInterval={};
  for (const [interval,intervalMs,count] of [["15m",900000,120],["60m",3600000,120],["1d",86400000,80]]) {
    const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
    let close=2600;
    candlesByInterval[interval]=Array.from({length:count},(_,i)=>{
      const previous=close;
      close+=i%2===0?0.5:-0.3;
      if(i===count-1) close=previous+0.5;
      return {timestamp:new Date(lastClosed-(count-1-i)*intervalMs).toISOString(),
        open:previous,high:Math.max(previous,close)+0.2,
        low:Math.min(previous,close)-0.2,close};
    });
  }
  const requestedRanges=[];
  globalThis.fetch=async url=>{
    const parsed=new URL(String(url));
    const interval=parsed.searchParams.get("interval");
    if(parsed.hostname==="biquote.io")
      return new Response(JSON.stringify(biquoteFixture(candlesByInterval[interval==="1h"?"60m":interval]||[],interval==="1h"?"60m":interval)),
        {status:200,headers:{"content-type":"application/json"}});
    requestedRanges.push({interval,range:parsed.searchParams.get("range")});
    return new Response(JSON.stringify(xausChartFixture(candlesByInterval[interval]||[])),
      {status:200,headers:{"content-type":"application/json"}});
  };
  try {
    const firstResponse=await worker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"),env);
    const firstBody=await firstResponse.json();
    assert.equal(firstResponse.status,200);
    assert.equal(firstBody.signal,"NO_TRADE");
    assert.equal(firstBody.signal_eligible,false);
    assert.equal(firstBody.signal_stability.status,"NO_DIRECTIONAL_CANDIDATE");
    assert.equal(firstBody.archive_status,"SKIPPED");
    fakeNow+=21_000;
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"),env);
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.market_data_status,"DEGRADED");
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(body.signal_quality.status,"BLOCKED");
    assert.ok(body.signal_quality.blocked_reasons.some(reason=>/independent source provenance/i.test(reason)));
    assert.equal(body.signal_stability.status,"NO_DIRECTIONAL_CANDIDATE");
    assert.equal(body.archive_status,"SKIPPED");
    for(const source of body.market_sources){
      assert.equal(source.source_quality,"CONVERGED");
      assert.equal(source.source_consensus.status,"CONVERGED");
      assert.equal(source.source_consensus.independence_status,"UNVERIFIED");
      assert.equal(source.data_quality.status,"CLEAN");
    }
    assert.equal(body.market_provider,"XAUS+BIQUOTE");
  } finally { globalThis.fetch=originalFetch; }
});
test("multi-timeframe signal reports the actual BIQUOTE fallback provider per timeframe", async () => {
  const originalFetch=globalThis.fetch;
  const candlesByInterval={};
  for(const [interval,intervalMs,count] of [["15m",900000,120],["60m",3600000,120],["1d",86400000,80]]){
    const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
    let close=2600;
    candlesByInterval[interval]=Array.from({length:count},(_,i)=>{
      const previous=close;close+=i%2===0?0.5:-0.3;if(i===count-1)close=previous+0.5;
      return {timestamp:new Date(lastClosed-(count-1-i)*intervalMs).toISOString(),
        open:previous,high:Math.max(previous,close)+0.2,
        low:Math.min(previous,close)-0.2,close};
    });
  }
  globalThis.fetch=async target=>{
    const url=new URL(String(target));
    if(url.hostname==="xaus.com"){
      const interval=url.searchParams.get("interval");
      if(interval==="15m"){
        const stale=xausChartFixture(candlesByInterval[interval]);
        stale.data_state={status:"stale",as_of:"2020-01-01T00:00:00.000Z",age_seconds:999999};
        return new Response(JSON.stringify(stale),{status:200,headers:{"content-type":"application/json"}});
      }
      return new Response(JSON.stringify(xausChartFixture(candlesByInterval[interval]||[])),
        {status:200,headers:{"content-type":"application/json"}});
    }
    if(url.hostname==="biquote.io"){
      const interval=url.searchParams.get("interval")==="1h"?"60m":url.searchParams.get("interval");
      return new Response(JSON.stringify(biquoteFixture(candlesByInterval[interval==="1h"?"60m":interval]||[],interval==="1h"?"60m":interval)),
        {status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected provider URL "+url.href);
  };
  try{
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.market_provider,"BIQUOTE+XAUS");
    assert.equal(body.market_sources.find(x=>x.interval==="15m").provider,"BIQUOTE");
    assert.match(body.market_sources.find(x=>x.interval==="15m").fallback_reason||"",/XAUS OHLC provider data state is stale/i,JSON.stringify(body.market_sources));
    assert.equal(body.market_sources.find(x=>x.interval==="60m").provider,"XAUS");
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});

test("multi-timeframe endpoint blocks signals when any timeframe has candle gaps", async () => {
  const originalFetch=globalThis.fetch;
  const originalNow=Date.now;
  Date.now=()=>Date.parse("2026-11-25T18:00:00Z");
  const candlesByInterval={};
  for(const [interval,intervalMs,count] of [["15m",900000,120],["60m",3600000,120],["1d",86400000,80]]){
    const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
    let close=2600;
    candlesByInterval[interval]=Array.from({length:count},(_,i)=>{
      const previous=close;close+=i%2===0?0.5:-0.3;if(i===count-1)close=previous+0.5;
      const historicalOffset=i<60?1:0;
      return {timestamp:new Date(lastClosed-(count-1-i+historicalOffset)*intervalMs).toISOString(),
        open:previous,high:Math.max(previous,close)+0.2,low:Math.min(previous,close)-0.2,close};
    });
  }
  globalThis.fetch=async url=>{
    const parsed=new URL(String(url));
    const interval=parsed.searchParams.get("interval");
    if(parsed.hostname==="biquote.io")
      return new Response(JSON.stringify(biquoteFixture(candlesByInterval[interval==="1h"?"60m":interval]||[],interval==="1h"?"60m":interval)),
        {status:200,headers:{"content-type":"application/json"}});
    return new Response(JSON.stringify(xausChartFixture(candlesByInterval[interval]||[])),
      {status:200,headers:{"content-type":"application/json"}});
  };
  try{
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"),{OHLC_PROVIDER_INDEPENDENCE_VERIFIED:"true"});
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.market_data_status,"DEGRADED");
    assert.equal(body.timeframes["15m"].data_status,"GAPPED");
    assert.equal(body.signal_quality.status,"BLOCKED");
    assert.equal(body.signal_quality.checks.find(x=>x.id==="all_timeframe_data_quality_and_source_consensus").passed,false);
    assert.ok(body.signal_quality.blocked_reasons.some(x=>/candle gaps|source consensus/i.test(x)));
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("multi-timeframe signal is never archived without independently verified provider lineage", async () => {
  const originalFetch=globalThis.fetch;
  let fakeNow=Date.now();
  const store=new Map();
  const kv={
    async put(key,value,options){store.set(key,{value:JSON.parse(value),options});},
    async list({prefix,limit}){return {keys:[...store.keys()].filter(k=>k.startsWith(prefix)).slice(0,limit).map(name=>({name}))};},
    async get(key,type){const item=store.get(key);return item?item.value:null;}
  };
  const candlesByInterval={};
  for(const [interval,intervalMs,count] of [["15m",900000,120],["60m",3600000,120],["1d",86400000,80]]){
    const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
    let close=2600;
    candlesByInterval[interval]=Array.from({length:count},(_,i)=>{
      const previous=close;close+=i%2===0?0.5:-0.3;if(i===count-1)close=previous+0.5;
      return {timestamp:new Date(lastClosed-(count-1-i)*intervalMs).toISOString(),
        open:previous,high:Math.max(previous,close)+0.2,low:Math.min(previous,close)-0.2,close};
    });
  }
  globalThis.fetch=async url=>{
    const parsed=new URL(String(url));
    const interval=parsed.searchParams.get("interval");
    if(parsed.hostname==="biquote.io")
      return new Response(JSON.stringify(biquoteFixture(candlesByInterval[interval==="1h"?"60m":interval]||[],interval==="1h"?"60m":interval)),
        {status:200,headers:{"content-type":"application/json"}});
    return new Response(JSON.stringify(xausChartFixture(candlesByInterval[interval]||[])),
      {status:200,headers:{"content-type":"application/json"}});
  };
  try{
    const env={SIGNAL_HISTORY:kv,__signalClock:()=>fakeNow,OHLC_PROVIDER_INDEPENDENCE_VERIFIED:"true"};
    const first=await worker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"),env);
    const firstBody=await first.json();
    assert.equal(firstBody.signal,"NO_TRADE");
    assert.equal(firstBody.signal_eligible,false);
    assert.equal(firstBody.market_data_status,"DEGRADED");
    assert.equal(firstBody.signal_quality.status,"BLOCKED");
    assert.equal(firstBody.signal_stability.status,"NO_DIRECTIONAL_CANDIDATE");
    assert.equal(store.size,0,"unverified provider lineage must never create archived directional signals");
    fakeNow+=21_000;
    const second=await worker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"),env);
    const secondBody=await second.json();
    assert.equal(secondBody.signal,"NO_TRADE");
    assert.equal(secondBody.signal_eligible,false);
    assert.equal(store.size,0);
    const history=await worker.fetch(new Request("https://unit.test/v1/signals/history?limit=20"),env);
    const historyBody=await history.json();
    assert.equal(history.status,200);
    assert.equal(historyBody.count,0);
  }finally{globalThis.fetch=originalFetch;}
});

test("signal performance uses next candle open, completed horizons and refuses candle gaps", async () => {
  const originalFetch=globalThis.fetch;
  const store=new Map();
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:40},(_,i)=>{
    const open=2600+i;
    return {timestamp:new Date(lastClosed-(39-i)*intervalMs).toISOString(),
      open,high:open+2,low:open-1,close:open+1};
  });
  const signalTime=candles[10].timestamp;
  // Equivalent UTC offset notation must match the same candle timestamp.
  const signalTimeWithOffset=signalTime.replace("Z","+00:00");
  store.set("xau:latest:sample",{signal:"BUY",symbol:"xau",confidence:80,entry:2610,stop_loss:2600,take_profit:2630,
    market_data_status:"LIVE",execution_enabled:false,
    archive_source:"validated completed OHLC multi-timeframe evaluation",
    last_candle_at:signalTimeWithOffset,recorded_at:new Date(Date.parse(signalTime)+1000).toISOString()});
  store.set("xau:latest:no-trade",{signal:"NO_TRADE",symbol:"xau",confidence:0,
    market_data_status:"LIVE",execution_enabled:false,
    archive_source:"validated completed OHLC multi-timeframe evaluation",
    last_candle_at:signalTimeWithOffset,recorded_at:new Date(Date.parse(signalTime)+1000).toISOString()});
  store.set("xau:latest:invalid",{signal:"BUY",symbol:"xau",confidence:150,entry:2610,stop_loss:2600,take_profit:2630,
    market_data_status:"LIVE",execution_enabled:false,
    archive_source:"validated completed OHLC multi-timeframe evaluation",
    last_candle_at:signalTimeWithOffset,recorded_at:new Date(Date.parse(signalTime)+1000).toISOString()});
  const kv={async list({prefix,limit}){return {keys:[...store.keys()].filter(k=>k.startsWith(prefix)).slice(0,limit).map(name=>({name}))};},
    async get(key){return store.get(key)||null;}};
  globalThis.fetch=async url=>new Response(JSON.stringify(xausChartFixture(candles)),
    {status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),{SIGNAL_HISTORY:kv});
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.directional_signals,1);
    assert.deepEqual(body.archive_quality,{fetched_records:3,valid_records:2,invalid_records:1,
      directional_records:1,non_directional_records:1,
      note:"Invalid archive entries and valid NO_TRADE records are excluded from directional outcome scoring."});
    assert.equal(body.history_coverage.requested_retention_days,90);
    assert.equal(body.history_coverage.candle_count,40);
    assert.ok(body.history_coverage.coverage_days>1.6&&body.history_coverage.coverage_days<1.7);
    assert.equal(body.history_coverage.covers_retention_window,false);
    assert.equal(body.horizons.find(x=>x.horizon_candles===1).scored,1);
    const oneTrade=body.horizons.find(x=>x.horizon_candles===1);
    assert.deepEqual(oneTrade.win_rate_ci_95_pct,{lower_pct:0,upper_pct:79.35,method:"WILSON_95"});
    assert.match(body.win_rate_uncertainty_note,/not a forecast/);
    assert.equal(body.horizons.find(x=>x.horizon_candles===4).scored,1);
    assert.equal(body.horizons.find(x=>x.horizon_candles===24).scored,1);
    assert.ok(body.horizons.every(x=>x.pending===0&&x.unavailable===0));
    assert.ok(body.horizons.every(x=>x.non_overlapping_scored===1&&x.overlapping_scored===0));
    assert.ok(body.horizons.every(x=>x.overlap_fraction_pct===0));
    // Two hourly signals have overlapping 4h forward windows, but not 1h windows.
    store.set("xau:latest:second",{...store.get("xau:latest:sample"),
      last_candle_at:candles[11].timestamp,
      recorded_at:new Date(Date.parse(candles[11].timestamp)+1000).toISOString()});
    const overlapResponse=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),{SIGNAL_HISTORY:kv});
    const overlapBody=await overlapResponse.json();
    const oneHour=overlapBody.horizons.find(x=>x.horizon_candles===1);
    const fourHour=overlapBody.horizons.find(x=>x.horizon_candles===4);
    assert.equal(oneHour.scored,2);
    assert.equal(oneHour.non_overlapping_scored,2);
    assert.equal(oneHour.overlapping_scored,0);
    assert.equal(fourHour.scored,2);
    assert.equal(fourHour.non_overlapping_scored,1);
    assert.equal(fourHour.overlapping_scored,1);
    assert.equal(fourHour.overlap_fraction_pct,50);
    assert.equal(fourHour.non_overlapping_win_rate_pct,0);
    assert.match(overlapBody.overlap_diagnostics_note,/correlated observations/);
    store.delete("xau:latest:second");
    assert.equal(body.outcomes[0].outcomes[1].entry_price,candles[11].open);
    assert.equal(body.outcomes[0].outcomes[1].entry_basis,"next_completed_candle_open");
    assert.equal(body.cost_model.fee_bps_per_side,10);
    assert.equal(body.cost_model.slippage_bps_per_side,5);
    assert.equal(body.cost_model.spread_bps_full,0);
    assert.ok(body.outcomes[0].outcomes[1].gross_return_pct>=body.outcomes[0].outcomes[1].return_pct);
    const expensiveResponse=await worker.fetch(new Request(
      "https://unit.test/v1/signals/performance?fee_bps=100&slippage_bps=50&spread_bps=100"),{SIGNAL_HISTORY:kv});
    const expensiveBody=await expensiveResponse.json();
    const baseOne=body.horizons.find(x=>x.horizon_candles===1);
    const expensiveOne=expensiveBody.horizons.find(x=>x.horizon_candles===1);
    assert.ok(expensiveOne.average_net_return_pct<baseOne.average_net_return_pct);
    assert.equal(expensiveBody.horizons[0].average_gross_return_pct,baseOne.average_gross_return_pct);
    const invalidCostResponse=await worker.fetch(new Request(
      "https://unit.test/v1/signals/performance?fee_bps=501"),{SIGNAL_HISTORY:kv});
    assert.equal(invalidCostResponse.status,400);
    assert.equal(body.execution_enabled,false);
    assert.equal(body.sample_quality.minimum_context_samples,30);
    assert.equal(body.sample_quality.maximum_scored_samples,1);
    assert.equal(body.sample_quality.status,"BELOW_CONTEXT_THRESHOLD");
    assert.equal(body.period_breakdown.length,1);
    assert.equal(body.period_breakdown[0].period,signalTime.slice(0,7));
    assert.equal(body.period_breakdown[0].horizons[1].scored,1);
    assert.equal(body.period_breakdown[0].horizons[1].sample_status,"INSUFFICIENT_SAMPLE");
    assert.equal(body.period_breakdown[0].horizons[1].average_net_return_pct,
      body.horizons.find(x=>x.horizon_candles===1).average_net_return_pct);
    assert.match(body.period_breakdown_note,/not portfolio returns/);
    assert.equal(body.regime_breakdown.length,1);
    assert.equal(body.regime_breakdown[0].regime,"INSUFFICIENT_DATA");
    assert.equal(body.regime_breakdown[0].tradeable,false);
    assert.equal(body.regime_breakdown[0].horizons[1].scored,1);
    assert.equal(body.regime_breakdown[0].horizons[1].sample_status,"INSUFFICIENT_SAMPLE");
    assert.match(body.regime_breakdown_note,/only from completed candles/);
    assert.equal(body.confidence_breakdown.length,1);
    assert.equal(body.confidence_breakdown[0].confidence_band,"VERY_STRONG_80_100");
    assert.equal(body.confidence_breakdown[0].horizons[1].scored,1);
    assert.equal(body.confidence_breakdown[0].horizons[1].sample_status,"INSUFFICIENT_SAMPLE");
    assert.match(body.confidence_breakdown_note,/not a probability/);
    assert.equal(body.unavailable_diagnostics.outside_candle_range,0);
    assert.equal(body.unavailable_diagnostics.missing_candle_within_range,0);
    assert.match(body.warning,/not evidence of future profitability/);
    const outsideKey="xau:latest:outside";
    store.set(outsideKey,{signal:"SELL",symbol:"xau",confidence:70,entry:2600,stop_loss:2610,take_profit:2580,
      market_data_status:"LIVE",execution_enabled:false,
      archive_source:"validated completed OHLC multi-timeframe evaluation",
      last_candle_at:new Date(Date.parse(candles[0].timestamp)-3600000).toISOString(),
      recorded_at:new Date().toISOString()});
    const outsideResponse=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),{SIGNAL_HISTORY:kv});
    const outsideBody=await outsideResponse.json();
    assert.equal(outsideBody.unavailable_diagnostics.outside_candle_range,1);
    assert.equal(outsideBody.unavailable_diagnostics.missing_candle_within_range,0);
    store.delete(outsideKey);
    const gapCandles=candles.filter((_,i)=>i!==11);
    globalThis.fetch=async url=>new Response(JSON.stringify(xausChartFixture(gapCandles)),
      {status:200,headers:{"content-type":"application/json"}});
    const gapResponse=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),{SIGNAL_HISTORY:kv});
    const gapBody=await gapResponse.json();
    assert.equal(gapResponse.status,200);
    assert.equal(gapBody.outcomes[0].outcomes[1].status,"DATA_GAP");
    assert.equal(gapBody.horizons.find(x=>x.horizon_candles===1).scored,0);
    assert.equal(gapBody.horizons.find(x=>x.horizon_candles===4).scored,0);
    assert.equal(gapBody.horizons.find(x=>x.horizon_candles===1).unavailable,1);
    assert.equal(gapBody.horizons.find(x=>x.horizon_candles===4).unavailable,1);
    store.set("xau:latest:sample",{...store.get("xau:latest:sample"),
      last_candle_at:candles.at(-1).timestamp,
      recorded_at:new Date(Date.parse(candles.at(-1).timestamp)+1000).toISOString()});
    const pendingResponse=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),{SIGNAL_HISTORY:kv});
    const pendingBody=await pendingResponse.json();
    assert.equal(pendingResponse.status,200);
    assert.ok(pendingBody.horizons.every(x=>x.pending===1&&x.unavailable===0));
  } finally { globalThis.fetch=originalFetch; }
});

test("signal performance paginates the full retained archive beyond one KV page", async () => {
  const originalFetch=globalThis.fetch;
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:40},(_,i)=>{
    const open=2600+i;
    return {timestamp:new Date(lastClosed-(39-i)*intervalMs).toISOString(),
      open,high:open+2,low:open-1,close:open+1};
  });
  const signalTime=candles[10].timestamp;
  const store=new Map();
  const valid={signal:"BUY",symbol:"xau",confidence:80,entry:2610,stop_loss:2600,take_profit:2630,
    market_data_status:"LIVE",execution_enabled:false,
    archive_source:"validated completed OHLC multi-timeframe evaluation",
    last_candle_at:signalTime,recorded_at:new Date(Date.parse(signalTime)+1000).toISOString()};
  for(let i=0;i<1001;i++) store.set("xau:latest:page-"+i,valid);
  const names=[...store.keys()].map(name=>({name}));
  const kv={
    async list({prefix,cursor,limit}) {
      const matching=names.filter(item=>item.name.startsWith(prefix));
      if(!cursor) return {keys:matching.slice(0,limit),list_complete:false,cursor:"next-page"};
      return {keys:matching.slice(limit),list_complete:true};
    },
    async get(key){return store.get(key)||null;}
  };
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),
    {status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),{SIGNAL_HISTORY:kv});
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.record_count,1001);
    assert.equal(body.history_pages,2);
    assert.equal(body.directional_signals,1001);
    assert.equal(body.horizons.find(x=>x.horizon_candles===1).scored,1001);
    assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;}
});

test("signal history and performance ignore malformed or execution-enabled archived records", async () => {
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:40},(_,i)=>{
    const open=2600+i;
    return {timestamp:new Date(lastClosed-(39-i)*intervalMs).toISOString(),
      open,high:open+2,low:open-1,close:open+1};
  });
  const valid={signal:"BUY",symbol:"xau",confidence:80,entry:2610,stop_loss:2600,take_profit:2630,
    market_data_status:"LIVE",execution_enabled:false,
    archive_source:"validated completed OHLC multi-timeframe evaluation",
    last_candle_at:candles[10].timestamp,recorded_at:new Date(Date.parse(candles[10].timestamp)+1000).toISOString()};
  const store=new Map([
    ["xau:latest:valid",valid],
    ["xau:latest:forged",{...valid,execution_enabled:true}],
    ["xau:latest:bad-price",{...valid,entry:NaN}],
    ["xau:latest:bad-source",{...valid,archive_source:"untrusted"}]
  ]);
  const kv={async list({prefix,limit}){return {keys:[...store.keys()].filter(k=>k.startsWith(prefix)).slice(0,limit).map(name=>({name}))};},
    async get(key){return store.get(key)||null;}};
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),
    {status:200,headers:{"content-type":"application/json"}});
  try{
    const env={SIGNAL_HISTORY:kv};
    const history=await worker.fetch(new Request("https://unit.test/v1/signals/history?limit=20"),env);
    const historyBody=await history.json();
    assert.equal(historyBody.count,1);
    assert.equal(historyBody.records[0].signal,"BUY");
    const performance=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),env);
    const performanceBody=await performance.json();
    assert.equal(performanceBody.directional_signals,1);
    assert.equal(performanceBody.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});

test("signal performance returns unavailable without storage or when the candle provider fails", async () => {
  const noStorage=await worker.fetch(new Request("https://unit.test/v1/signals/performance"));
  assert.equal(noStorage.status,503);
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response("provider down",{status:503});
  try {
    const kv={async list(){return {keys:[]};},async get(){return null;}};
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),{SIGNAL_HISTORY:kv});
    assert.equal(response.status,502);
    assert.equal((await response.json()).execution_enabled,false);
  } finally { globalThis.fetch=originalFetch; }
});

test("Telegram alerts are withheld when provider independence is not verified", async () => {
  const originalFetch=globalThis.fetch;
  let fakeNow=Date.now();
  const store=new Map();
  const kv={
    async put(key,value){store.set(key,JSON.parse(value));},
    async list({prefix,limit}){return {keys:[...store.keys()].filter(k=>k.startsWith(prefix)).sort().slice(0,limit).map(name=>({name}))};},
    async get(key){return store.get(key)||null;}
  };
  const candlesByInterval={};
  for(const [interval,intervalMs,count] of [["15m",900000,120],["60m",3600000,120],["1d",86400000,80]]){
    const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
    let close=2600;
    candlesByInterval[interval]=Array.from({length:count},(_,i)=>{
      const previous=close;close+=i%2===0?0.5:-0.3;if(i===count-1)close=previous+0.5;
      return {timestamp:new Date(lastClosed-(count-1-i)*intervalMs).toISOString(),
        open:previous,high:Math.max(previous,close)+0.2,low:Math.min(previous,close)-0.2,close};
    });
  }
  const sent=[];
  globalThis.fetch=async url=>{
    const target=String(url);
    if(target.includes("api.telegram.org")){
      sent.push(target);
      return new Response(JSON.stringify({ok:true,result:{message_id:1}}),{status:200,headers:{"content-type":"application/json"}});
    }
    const parsed=new URL(target);
    const interval=parsed.searchParams.get("interval");
    if(parsed.hostname==="biquote.io")
      return new Response(JSON.stringify(biquoteFixture(candlesByInterval[interval==="1h"?"60m":interval]||[],interval==="1h"?"60m":interval)),
        {status:200,headers:{"content-type":"application/json"}});
    return new Response(JSON.stringify(xausChartFixture(candlesByInterval[interval]||[])),{status:200,headers:{"content-type":"application/json"}});
  };
  try{
    const env={SIGNAL_HISTORY:kv,BOT_TOKEN:"test-token",SIGNAL_ALERT_CHAT_ID:"12345",
      __signalClock:()=>fakeNow,OHLC_PROVIDER_INDEPENDENCE_VERIFIED:"true"};
    const request=()=>new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau");
    const first=await worker.fetch(request(),env);
    const firstBody=await first.json();
    assert.equal(firstBody.signal,"NO_TRADE");
    assert.equal(firstBody.signal_eligible,false);
    assert.equal(sent.length,0);
    fakeNow+=21_000;
    const second=await worker.fetch(request(),env);
    const secondBody=await second.json();
    assert.equal(secondBody.signal,"NO_TRADE");
    assert.equal(secondBody.signal_eligible,false);
    assert.equal(secondBody.alert_status,"NOT_CONFIGURED");
    assert.equal(sent.length,0,"manual attestation cannot authorize an alert");
  }finally{globalThis.fetch=originalFetch;}
});

test("Telegram /signals command returns the latest archived signal", async () => {
  const originalFetch=globalThis.fetch;
  const store=new Map([["xau:latest:0000000000001",{signal:"BUY",confidence:80,trend:"BULLISH",
    recorded_at:"2026-11-24T12:00:00.000Z",entry:2650,stop_loss:2600,take_profit:2750}]]);
  const kv={async list({prefix,limit}){return {keys:[...store.keys()].filter(k=>k.startsWith(prefix)).slice(0,limit).map(name=>({name}))};},
    async get(key){return store.get(key)||null;}};
  let telegramBody=null;
  globalThis.fetch=async(url,options)=>{
    if(String(url).includes("api.telegram.org")){telegramBody=JSON.parse(options.body);return new Response(JSON.stringify({ok:true}),{status:200});}
    throw new Error("Unexpected external request");
  };
  try{
    const env={BOT_TOKEN:"test-token",TELEGRAM_WEBHOOK_SECRET:"test-secret",SIGNAL_HISTORY:kv};
    const response=await worker.fetch(new Request("https://unit.test/telegram/webhook",{
      method:"POST",headers:{"content-type":"application/json","X-Telegram-Bot-Api-Secret-Token":"test-secret"},
      body:JSON.stringify({message:{chat:{id:77},text:"/signals"}})
    }),env);
    assert.equal(response.status,200);
    assert.match(telegramBody.text,/خرید/);
    assert.match(telegramBody.text,/ورود: 2650/);
  }finally{globalThis.fetch=originalFetch;}
});

test("multi-timeframe endpoint fails closed if any timeframe is unavailable", async () => {
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const interval=new URL(String(url)).searchParams.get("interval");
    if(interval==="15m") return new Response("upstream down",{status:503});
    const intervalMs=interval==="1d"?86400000:3600000;
    const count=80,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
    const candles=Array.from({length:count},(_,i)=>{
      const close=2600+i*0.2;
      return {timestamp:new Date(lastClosed-(count-1-i)*intervalMs).toISOString(),
        open:close-0.1,high:close+0.2,low:close-0.2,close};
    });
    return new Response(JSON.stringify(xausChartFixture(candles)),{status:200,headers:{"content-type":"application/json"}});
  };
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.confidence,0);
    assert.equal(body.data_status,"UNAVAILABLE");
    assert.equal(body.market_data_status,"DEGRADED");
    assert.equal(body.signal_quality.status,"BLOCKED");
    assert.equal(body.execution_enabled,false);
    assert.deepEqual(Object.keys(body.timeframes).sort(),["15m","1d","60m"]);
    for(const interval of ["15m","60m","1d"]) {
      assert.equal(body.timeframes[interval].data_status,"UNAVAILABLE");
      assert.deepEqual(body.timeframes[interval].source_consensus.required_providers,["XAUS","BIQUOTE"]);
    }
  } finally { globalThis.fetch=originalFetch; }
});


test("position sizing rounds down to broker lot step and stays within risk budget", async () => {
  const response=await worker.fetch(new Request("https://unit.test/v1/risk/position-size",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({equity:100000,entry:2000,stop_loss:1990,
      contract_value_per_price_unit:100,lot_step:0.3,min_lot:0.3,max_lot:5})
  }));
  const body=await response.json();
  assert.equal(response.status,200);
  assert.equal(body.allowed,true);
  assert.equal(body.lots,0.9);
  assert.ok(body.estimated_loss_at_stop<=body.risk_amount);
  assert.equal(body.lot_step,0.3);
  assert.equal(body.sizing_status,"ESTIMATE_ONLY");
  assert.equal(body.data_verified,false);
  assert.equal(body.broker_specs_verified,false);
  assert.equal(body.order_authorized,false);
  assert.equal(body.execution_enabled,false);
});

test("position sizing blocks a size below broker minimum after rounding", async () => {
  const response=await worker.fetch(new Request("https://unit.test/v1/risk/position-size",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({equity:10000,entry:2000,stop_loss:1990,
      contract_value_per_price_unit:100,lot_step:0.1,min_lot:0.2,max_lot:5})
  }));
  const body=await response.json();
  assert.equal(response.status,200);
  assert.equal(body.allowed,false);
  assert.equal(body.lots,0);
  assert.match(body.reason,/below the broker minimum/i);
});

test("position sizing rejects invalid broker lot constraints", async () => {
  const response=await worker.fetch(new Request("https://unit.test/v1/risk/position-size",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({equity:100000,entry:2000,stop_loss:1990,
      contract_value_per_price_unit:100,lot_step:0,min_lot:0.01})
  }));
  assert.equal(response.status,400);
});


test("walk-forward backtest selects parameters on past data and evaluates later unseen folds", async () => {
  const candles=Array.from({length:240},(_,i)=>{
    const close=2500+i*0.35+Math.sin(i/4)*3+Math.sin(i/11)*1.5;
    const previous=i?2500+(i-1)*0.35+Math.sin((i-1)/4)*3+Math.sin((i-1)/11)*1.5:close-0.2;
    return {timestamp:new Date(Date.UTC(2026,0,1)+i*3600000).toISOString(),
      open:previous,high:Math.max(previous,close)+0.8,low:Math.min(previous,close)-0.8,close};
  });
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/walk-forward",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,starting_capital:10000,fee_bps:10,slippage_bps:5})
  }));
  const body=await response.json();
  assert.equal(response.status,200);
  assert.equal(body.fold_count,3);
  assert.equal(body.folds.length,3);
  assert.equal(body.execution_enabled,false);
  assert.ok(["INSUFFICIENT_SAMPLE","CONSISTENT_POSITIVE","CONSISTENT_NEGATIVE","MIXED"].includes(body.stability.status));
  assert.equal(body.stability.positive_folds+body.stability.negative_folds+body.folds.filter(f=>f.out_of_sample_return_pct===0).length,3);
  assert.equal(body.stability.sample_sufficient,body.total_out_of_sample_trades>=20&&body.stability.min_fold_trades>=5);
  assert.ok(Number.isFinite(body.stability.median_fold_return_pct));
  assert.ok(body.stability.fold_return_range_pct>=0);
  assert.equal(body.regime_diagnostics.lookahead_used,false);
  assert.ok(body.regime_diagnostics.buckets.every(b=>
    b.average_atr_pct===null||Number.isFinite(b.average_atr_pct)));
  assert.ok(Array.isArray(body.regime_diagnostics.buckets));
  assert.equal(body.regime_diagnostics.buckets.reduce((sum,b)=>sum+b.bars,0),108);
  for(const fold of body.folds){
    assert.ok(["TRENDING","RANGE","HIGH_VOLATILITY","TRANSITIONAL","UNAVAILABLE"].includes(fold.regime_diagnostics.first_bar_regime));
    assert.equal(fold.regime_diagnostics.buckets.reduce((sum,b)=>sum+b.bars,0),36);
    assert.ok(Date.parse(fold.test_start)>Date.parse(fold.training_end));
    assert.equal(fold.evaluation_window_start_at,fold.test_start);
    assert.equal(fold.test_window_start_open_included,true);
    assert.ok(fold.first_test_fill_at===null||Date.parse(fold.first_test_fill_at)>=Date.parse(fold.test_start));
    assert.equal(fold.first_test_fill_on_window_open,fold.first_test_fill_at===fold.test_start);
    assert.ok(["EMA9/EMA21","EMA12/EMA26","EMA20/EMA50"].includes(fold.selected_strategy));
    assert.ok(Number.isFinite(fold.out_of_sample_return_pct));
  }
});



test("walk-forward parameter selection is invariant to unseen first-fold test prices",async()=>{
  const candles=Array.from({length:240},(_,i)=>{
    const close=2500+i*.35+Math.sin(i/4)*3+Math.sin(i/11)*1.5;
    const previous=i?2500+(i-1)*.35+Math.sin((i-1)/4)*3+Math.sin((i-1)/11)*1.5:close-.2;
    return {timestamp:new Date(Date.UTC(2026,0,1)+i*3600000).toISOString(),
      open:previous,high:Math.max(previous,close)+.8,low:Math.min(previous,close)-.8,close};
  });
  const call=async rows=>(await worker.fetch(new Request("https://unit.test/v1/backtest/walk-forward",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles:rows,timeframe_minutes:60})
  }))).json();
  const baseline=await call(candles);
  const changed=[...candles];
  const firstTestIndex=Math.floor(candles.length*.55);
  let previous=changed[firstTestIndex-1].close;
  for(let i=firstTestIndex;i<changed.length;i++){
    const close=previous-0.9+Math.sin(i/2)*0.25;
    changed[i]={...changed[i],open:previous,high:Math.max(previous,close)+0.8,
      low:Math.min(previous,close)-0.8,close};
    previous=close;
  }
  const modified=await call(changed);
  assert.equal(modified.folds[0].selected_strategy,baseline.folds[0].selected_strategy);
  assert.equal(modified.folds[0].training_selection_score,baseline.folds[0].training_selection_score);
  assert.equal(modified.folds[0].training_return_pct,baseline.folds[0].training_return_pct);
  assert.equal(modified.folds[0].training_drawdown_pct,baseline.folds[0].training_drawdown_pct);
  assert.ok(Number.isFinite(modified.folds[0].out_of_sample_return_pct));
  assert.ok(Number.isFinite(baseline.folds[0].out_of_sample_return_pct));
});


test("walk-forward regime label for first test fill excludes that candle's future OHLC",async()=>{
  const candles=Array.from({length:240},(_,i)=>{
    const close=2500+i*.35+Math.sin(i/4)*3+Math.sin(i/11)*1.5;
    const previous=i?2500+(i-1)*.35+Math.sin((i-1)/4)*3+Math.sin((i-1)/11)*1.5:close-.2;
    return {timestamp:new Date(Date.UTC(2026,0,1)+i*3600000).toISOString(),
      open:previous,high:Math.max(previous,close)+.8,low:Math.min(previous,close)-.8,close};
  });
  const call=async rows=>(await worker.fetch(new Request("https://unit.test/v1/backtest/walk-forward",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles:rows,timeframe_minutes:60})
  }))).json();
  const baseline=await call(candles);
  const changed=[...candles];
  const firstTestIndex=Math.floor(candles.length*.55);
  const original=changed[firstTestIndex];
  const extremeClose=original.close*1.08;
  changed[firstTestIndex]={...original,open:original.open,close:extremeClose,
    high:Math.max(original.open,extremeClose)+1,low:Math.min(original.open,extremeClose)-1};
  const modified=await call(changed);
  assert.equal(baseline.folds[0].regime_diagnostics.first_bar_regime,
    modified.folds[0].regime_diagnostics.first_bar_regime);
  assert.equal(baseline.regime_diagnostics.lookahead_used,false);
});

test("walk-forward transaction costs include estimated exit cost on open positions",async()=>{
  const candles=Array.from({length:300},(_,i)=>{
    const close=2500+i*.05+Math.sin(i/5)*15+Math.sin(i/13)*5;
    const previous=i?2500+(i-1)*.05+Math.sin((i-1)/5)*15+Math.sin((i-1)/13)*5:close-.2;
    return {timestamp:new Date(Date.UTC(2026,0,1)+i*3600000).toISOString(),
      open:previous,high:Math.max(previous,close)+.8,low:Math.min(previous,close)-.8,close};
  });
  const call=async costs=>(await worker.fetch(new Request("https://unit.test/v1/backtest/walk-forward",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,timeframe_minutes:60,...costs})
  }))).json();
  const free=await call({fee_bps:0,slippage_bps:0,spread_bps:0});
  const costly=await call({fee_bps:20,slippage_bps:10,spread_bps:20});
  assert.ok(free.total_out_of_sample_trades>0);
  assert.ok(costly.compounded_out_of_sample_return_pct<free.compounded_out_of_sample_return_pct,
    JSON.stringify({free:free.compounded_out_of_sample_return_pct,costly:costly.compounded_out_of_sample_return_pct,trades:free.total_out_of_sample_trades}));
  assert.equal(costly.cost_model.spread_bps_per_side,10);
  assert.equal(costly.stress_test.cost_multiplier,2);
  assert.ok(Number.isFinite(costly.stress_test.compounded_out_of_sample_return_pct));
  assert.ok(costly.stress_test.folds_with_lower_return>=0);
  for(const fold of costly.folds){
    assert.ok(Number.isFinite(fold.stressed_out_of_sample_return_pct));
    assert.equal(fold.stress_return_delta_pct,
      Math.round((fold.stressed_out_of_sample_return_pct-fold.out_of_sample_return_pct)*10000)/10000);
  }
});

test("walk-forward rejects unsorted or duplicate input timestamps instead of silently sorting", async () => {
  const candles=Array.from({length:240},(_,i)=>{
    const close=2500+i*0.2;
    return {timestamp:new Date(Date.UTC(2026,0,1)+i*3600000).toISOString(),
      open:close-0.1,high:close+0.3,low:close-0.3,close};
  });
  const call=async rows=>worker.fetch(new Request("https://unit.test/v1/backtest/walk-forward",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({candles:rows,timeframe_minutes:60})
  }));
  const reordered=[...candles];[reordered[20],reordered[21]]=[reordered[21],reordered[20]];
  const outOfOrder=await call(reordered);
  assert.equal(outOfOrder.status,400);
  assert.match((await outOfOrder.json()).error,/strictly increasing in input order/i);
  const duplicate=[...candles];duplicate[21]={...duplicate[20]};
  const repeated=await call(duplicate);
  assert.equal(repeated.status,400);
  assert.match((await repeated.json()).error,/strictly increasing in input order/i);
});

test("EMA backtest rejects missing historical candles instead of bridging gaps", async () => {
  const candles=Array.from({length:120},(_,i)=>{
    const close=2500+i*0.2;
    return {timestamp:new Date(Date.UTC(2026,0,1)+(i+(i>=60?1:0))*3600000).toISOString(),
      open:close-0.1,high:close+0.3,low:close-0.3,close};
  });
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/ema-crossover",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,timeframe_minutes:60})
  }));
  const body=await response.json();
  assert.equal(response.status,400);
  assert.match(body.error,/history is gapped/i);
});

test("walk-forward backtest rejects missing historical candles before parameter selection", async () => {
  const candles=Array.from({length:240},(_,i)=>{
    const close=2500+i*0.35+Math.sin(i/4)*3;
    return {timestamp:new Date(Date.UTC(2026,0,1)+(i+(i>=120?1:0))*3600000).toISOString(),
      open:close-0.2,high:close+0.8,low:close-0.8,close};
  });
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/walk-forward",{
    method:"POST",headers:{"content-type":"application/json"},
    body:JSON.stringify({candles,timeframe_minutes:60})
  }));
  const body=await response.json();
  assert.equal(response.status,400);
  assert.match(body.error,/history is gapped/i);
});

test("walk-forward backtest rejects short history instead of reporting misleading results", async () => {
  const candles=Array.from({length:120},(_,i)=>{
    const close=2500+i*0.2;
    return {timestamp:new Date(Date.UTC(2026,0,1)+i*3600000).toISOString(),
      open:close-0.1,high:close+0.3,low:close-0.3,close};
  });
  const response=await worker.fetch(new Request("https://unit.test/v1/backtest/walk-forward",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({candles})
  }));
  const body=await response.json();
  assert.equal(response.status,400);
  assert.match(body.error,/180 to 5000/i);
});

test("market regime identifies trend and blocks range and high volatility", async () => {
  const make=(mode)=>{let close=2500;const lastClosed=Math.floor(Date.now()/3600000)*3600000-3600000;return Array.from({length:120},(_,i)=>{const prev=close;close+=mode==="trend"?0.9:mode==="range"?(i%2===0?0.12:-0.12):(i%2===0?25:-25);return {timestamp:new Date(lastClosed-(119-i)*3600000).toISOString(),open:prev,high:Math.max(prev,close)+(mode==="volatile"?10:0.2),low:Math.min(prev,close)-(mode==="volatile"?10:0.2),close};});};
  const original=globalThis.fetch;let mode="trend";
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(make(mode))),{status:200,headers:{"content-type":"application/json"}});
  try { const get=async()=>(await worker.fetch(new Request("https://unit.test/v1/market/regime?symbol=xau&interval=60m"))).json();
    let body=await get();assert.equal(body.status,"TRENDING");assert.equal(body.tradeable,true);
    mode="range";body=await get();assert.equal(body.status,"RANGE");assert.equal(body.tradeable,false);
    mode="volatile";body=await get();assert.equal(body.status,"HIGH_VOLATILITY");assert.equal(body.tradeable,false);assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=original;}
});
test("portfolio risk guard never authorizes manually supplied account figures",async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/risk/portfolio-check",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({equity:100000,day_start_equity:100000,peak_equity:105000,proposed_risk_fraction:0.01,open_positions:[{risk_amount:500}],max_open_risk_fraction:0.02,max_positions:3})}));
 const body=await response.json();assert.equal(response.status,200);assert.equal(body.allowed,false);assert.equal(body.status,"UNVERIFIED_ACCOUNT_DATA");assert.equal(body.data_verified,false);assert.equal(body.aggregate_risk_amount,1500);assert.equal(body.execution_enabled,false);
});
test("portfolio risk guard blocks daily loss and peak drawdown",async()=>{
 const call=async payload=>(await worker.fetch(new Request("https://unit.test/v1/risk/portfolio-check",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(payload)}))).json();
 const base={equity:97000,day_start_equity:100000,peak_equity:110000,open_positions:[]};
 const daily=await call(base);assert.equal(daily.allowed,false);assert.match(daily.reason,/Daily loss limit/);
 const dd=await call({...base,equity:101000,day_start_equity:101000});assert.equal(dd.allowed,false);assert.match(dd.reason,/drawdown limit/);
});
test("portfolio risk guard blocks excessive aggregate risk and concurrent positions",async()=>{
 const call=async payload=>(await worker.fetch(new Request("https://unit.test/v1/risk/portfolio-check",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(payload)}))).json();
 const base={equity:100000,day_start_equity:100000,peak_equity:100000,proposed_risk_fraction:0.01};
 const exposure=await call({...base,open_positions:[{risk_amount:1500}]});assert.equal(exposure.allowed,false);assert.match(exposure.reason,/aggregate open plus proposed risk/i);
 const count=await call({...base,open_positions:[{risk_amount:100},{risk_amount:100},{risk_amount:100}]});assert.equal(count.allowed,false);assert.match(count.reason,/concurrent positions/i);
});
test("portfolio risk guard rejects proposed risk above the hard limit",async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/risk/portfolio-check",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({equity:100000,day_start_equity:100000,peak_equity:100000,proposed_risk_fraction:0.05})}));assert.equal(response.status,400);
});


test("SELL signal performance reports non-negative favorable and adverse excursions", async () => {
  const originalFetch=globalThis.fetch;
  const store=new Map();
  const intervalMs=3600000;
  const lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:40},(_,i)=>{
    const open=2600+i;
    return {timestamp:new Date(lastClosed-(39-i)*intervalMs).toISOString(),
      open,high:open+2,low:i===11?open:open-1,close:open+1};
  });
  store.set("xau:latest:sell-sample",{signal:"SELL",symbol:"xau",confidence:80,entry:2610,stop_loss:2620,take_profit:2590,
    market_data_status:"LIVE",execution_enabled:false,
    archive_source:"validated completed OHLC multi-timeframe evaluation",
    last_candle_at:candles[10].timestamp,recorded_at:new Date(Date.parse(candles[10].timestamp)+1000).toISOString()});
  const kv={async list({prefix,limit}){return {keys:[...store.keys()].filter(k=>k.startsWith(prefix)).slice(0,limit).map(name=>({name}))};},
    async get(key){return store.get(key)||null;}};
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),
    {status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/signals/performance"),{SIGNAL_HISTORY:kv});
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    const outcome=body.outcomes[0].outcomes[1];
    assert.equal(outcome.status,"SCORED");
    assert.ok(outcome.return_pct<0,"rising prices should be adverse for a SELL signal");
    assert.equal(outcome.max_favorable_pct,0,"a favorable excursion must never be negative");
    assert.ok(outcome.max_adverse_pct>0,"the rising market should create adverse excursion");
    assert.equal(body.execution_enabled,false);
  } finally { globalThis.fetch=originalFetch; }
});


test("API responses include baseline browser security headers", async () => {
  const response=await worker.fetch(new Request("https://unit.test/health"));
  assert.equal(response.headers.get("x-content-type-options"),"nosniff");
  assert.equal(response.headers.get("x-frame-options"),"DENY");
  assert.equal(response.headers.get("referrer-policy"),"no-referrer");
  assert.equal(response.headers.get("permissions-policy"),"camera=(), microphone=(), geolocation=()");
  assert.equal(response.headers.get("cache-control"),"no-store");
});

test("CORS preflight advertises only the API methods and content type header", async () => {
  const response=await worker.fetch(new Request("https://unit.test/health",{
    method:"OPTIONS",headers:{origin:"https://example.test","access-control-request-method":"POST"}
  }));
  assert.equal(response.status,200);
  assert.equal(response.headers.get("access-control-allow-methods"),"GET,POST,OPTIONS");
  assert.equal(response.headers.get("access-control-allow-headers"),"content-type,authorization");
  assert.equal(response.headers.get("access-control-max-age"),"86400");
  assert.equal(response.headers.get("x-frame-options"),"DENY");
});


test("portfolio risk guard rejects overflow in open exposure aggregation", async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/risk/portfolio-check",{
  method:"POST",headers:{"content-type":"application/json"},
  body:JSON.stringify({equity:1e308,day_start_equity:1e308,peak_equity:1e308,
   proposed_risk_fraction:0.01,max_open_risk_fraction:0.02,
   open_positions:[{risk_amount:1e308},{risk_amount:1e308}]})
 }));
 assert.equal(response.status,400);
 assert.match((await response.json()).error,/overflow/i);
});


test("position sizing rejects string and boolean numeric inputs", async()=>{
 const call=async payload=>worker.fetch(new Request("https://unit.test/v1/risk/position-size",{
  method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(payload)}));
 const base={equity:100000,entry:2000,stop_loss:1990,contract_value_per_price_unit:100};
 for(const payload of [{...base,equity:"100000"},{...base,entry:true},{...base,lot_step:"0.1"}]){
  const response=await call(payload);assert.equal(response.status,400);
 }
});

test("position sizing rounds down to broker maximum and valid lot step", async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/risk/position-size",{
  method:"POST",headers:{"content-type":"application/json"},
  body:JSON.stringify({equity:100000,entry:2000,stop_loss:1990,
   contract_value_per_price_unit:100,lot_step:0.1,min_lot:0.1,max_lot:0.75})
 }));
 const body=await response.json();
 assert.equal(response.status,200,JSON.stringify(body));
 assert.equal(body.allowed,true);
 assert.equal(body.lots,0.7);
 assert.ok(body.estimated_loss_at_stop<=body.risk_amount);
});

test("position sizing rejects broker minimum lot not aligned to step", async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/risk/position-size",{
  method:"POST",headers:{"content-type":"application/json"},
  body:JSON.stringify({equity:100000,entry:2000,stop_loss:1990,
   contract_value_per_price_unit:100,lot_step:0.1,min_lot:0.15,max_lot:1})
 }));
 assert.equal(response.status,400);
});


function paperFixture(){
 return Array.from({length:100},(_,i)=>{
  const close=i<30?3000-i*2:2940+(i-30)*4;
  return {timestamp:new Date(Date.now()-(99-i)*3600000).toISOString(),
   open:close-0.2,high:close+1,low:close-1,close};
 });
}

test("historical backtest fetches only verified completed XAUS candles and stays paper-only",async()=>{
 const originalFetch=globalThis.fetch;
 const intervalMs=3600000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
 const candles=Array.from({length:100},(_,i)=>{
  const close=i<30?3000-i*2:2940+(i-30)*4;
  return {timestamp:new Date(lastClosed-(99-i)*intervalMs).toISOString(),
   open:close-.2,high:close+1,low:close-1,close};
 });
 globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200});
 try{
  const response=await worker.fetch(new Request("https://unit.test/v1/paper-trading/backtest",{
   method:"POST",headers:{"content-type":"application/json"},
   body:JSON.stringify({symbol:"xau",interval:"60m",fast_period:3,slow_period:8,
    starting_capital:10000,risk_fraction:.01,contract_value_per_price_unit:1,fee_bps:2,slippage_bps:1})
  }));
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.mode,"PAPER_ONLY");assert.equal(body.execution_enabled,false);
  assert.equal(body.provider,"XAUS");assert.equal(body.symbol,"xau");
  assert.ok(body.candles===undefined);
  assert.ok(body.closed_trades>=0);assert.ok(body.data_quality.candle_count>=60);
  assert.match(body.history_note,/not a multi-year/i);
 }finally{globalThis.fetch=originalFetch;}
});

test("historical backtest rejects unsupported domestic instruments without fabricating data",async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/paper-trading/backtest",{
  method:"POST",headers:{"content-type":"application/json"},
  body:JSON.stringify({symbol:"gold-18k",interval:"60m",contract_value_per_price_unit:1})
 }));
 assert.equal(response.status,400);
});

test("paper trading simulation returns a trade journal and virtual equity without execution",async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/paper-trading/simulate",{
  method:"POST",headers:{"content-type":"application/json"},
  body:JSON.stringify({candles:paperFixture(),fast_period:3,slow_period:8,
   starting_capital:10000,risk_fraction:0.01,contract_value_per_price_unit:1,
   fee_bps:2,slippage_bps:1})
 }));
 const body=await response.json();
 assert.equal(response.status,200,JSON.stringify(body));
 assert.equal(body.mode,"PAPER_ONLY");
 assert.equal(body.execution_enabled,false);
 assert.equal(body.persistent_account,false);
 assert.equal(body.starting_capital,10000);
 assert.ok(Array.isArray(body.trades));
 assert.ok(Array.isArray(body.equity_curve));
 assert.ok(body.final_equity>0);
 assert.ok(body.trades.length>0,JSON.stringify(body));
 assert.ok(body.trades.every(t=>Number.isFinite(t.net_pnl)&&t.exit_reason));
 for(const trade of body.trades){
  const entryIndex=body.equity_curve.findIndex(point=>point.timestamp===trade.entry_time);
  assert.ok(entryIndex>0,"entry must occur on a later candle than its signal");
  const signalPoint=body.equity_curve[entryIndex-1];
  const priorClosed=body.trades.filter(closed=>Date.parse(closed.exit_time)<=Date.parse(signalPoint.timestamp))
   .sort((a,b)=>Date.parse(a.exit_time)-Date.parse(b.exit_time));
  const realizedBeforeEntry=priorClosed.length?priorClosed[priorClosed.length-1].equity_after:body.starting_capital;
  assert.equal(signalPoint.equity,realizedBeforeEntry,
   "a position must not affect equity before its next-candle-open entry");
 }
});

test("paper simulation charges commission once per side and applies spread separately",async()=>{
 const call=payload=>worker.fetch(new Request("https://unit.test/v1/paper-trading/simulate",{
  method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(payload)}));
 const base={candles:paperFixture(),fast_period:3,slow_period:8,starting_capital:10000,
  risk_fraction:0.01,contract_value_per_price_unit:1,fee_bps:2,slippage_bps:1,spread_bps:0};
 const zero=await call(base),wide=await call({...base,spread_bps:20});
 const a=await zero.json(),b=await wide.json();
 assert.equal(zero.status,200,JSON.stringify(a));assert.equal(wide.status,200,JSON.stringify(b));
 assert.equal(b.cost_model.spread_bps_full,20);
 assert.equal(b.cost_model.spread_bps_per_side,10);
 assert.ok(b.final_equity<a.final_equity,"wider spread must not improve simulated equity");
 assert.ok(b.trades.every(t=>Math.abs(t.fees)>=0));
 assert.equal(b.execution_enabled,false);
});

test("paper simulation rejects negative spread assumptions",async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/paper-trading/simulate",{
  method:"POST",headers:{"content-type":"application/json"},
  body:JSON.stringify({candles:paperFixture(),fast_period:3,slow_period:8,
   starting_capital:10000,risk_fraction:0.01,contract_value_per_price_unit:1,spread_bps:-1})
 }));
 assert.equal(response.status,400);
});

test("paper trading simulation rejects malformed and nonnumeric configuration",async()=>{
 const call=payload=>worker.fetch(new Request("https://unit.test/v1/paper-trading/simulate",{
  method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(payload)}));
 const base={candles:paperFixture(),fast_period:3,slow_period:8,
  starting_capital:10000,risk_fraction:0.01,contract_value_per_price_unit:1};
 const stringInput=await call({...base,starting_capital:"10000"});
 assert.equal(stringInput.status,400);
 const noContract=await call({...base,contract_value_per_price_unit:undefined});
 assert.equal(noContract.status,400);
 const duplicate=paperFixture();duplicate[40]=duplicate[39];
 const badCandles=await call({...base,candles:duplicate});
 assert.equal(badCandles.status,400);
});

test("paper trade journal reports bounded risk, fees and supported exit reasons",async()=>{
 const response=await worker.fetch(new Request("https://unit.test/v1/paper-trading/simulate",{
  method:"POST",headers:{"content-type":"application/json"},
  body:JSON.stringify({candles:paperFixture(),fast_period:3,slow_period:8,
   starting_capital:10000,risk_fraction:0.01,contract_value_per_price_unit:1,
   fee_bps:2,slippage_bps:1})
 }));
 const body=await response.json();
 assert.equal(response.status,200);
 assert.equal(body.execution_enabled,false);
 assert.deepEqual(body.cost_model,{fee_bps_per_side:2,slippage_bps_per_side:1,spread_bps_full:0,spread_bps_per_side:0});
 assert.ok(body.trades.every(t=>t.quantity>0&&Number.isFinite(t.fees)&&
  ["STOP_LOSS","STOP_GAP","TAKE_PROFIT","TAKE_PROFIT_GAP"].includes(t.exit_reason)));
});


function paperAccountEnv({allow=true,integrityOverride=null,createTradeError=null}={}) {
  const accounts=new Map();
  const registeredIds=new Set();
  return {
    __accounts:accounts,
    PAPER_ACCOUNTS:{
      getByName(name) {
        if(name==="__paper_bootstrap_guard__") return {
          allowCreation:async()=>allow,
          registerAccount:async(accountId)=>{registeredIds.add(accountId);return {registered:true};},
          listAccountIds:async()=>[...registeredIds]
        };
        return {
          createAccount:async(accountId,tokenHash,currency,capital,createdAt)=>{
            accounts.set(accountId,{tokenHash,currency,capital,createdAt});
            return {account_id:accountId,currency,starting_capital:capital,
              balance:capital,created_at:createdAt,trading_enabled:false};
          },
          getSummary:async(tokenHash)=>{
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            return {account_id:name,currency:a.currency,starting_capital:a.capital,
              balance:a.capital,realized_pnl:0,total_trades:0,open_trades:0,
              closed_trades:0,ledger_events:0,created_at:a.createdAt,
              trading_enabled:false,execution_enabled:false};
          },
          getIntegrityReport:async(tokenHash)=>{
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            if(integrityOverride)return {...integrityOverride,account_id:name};
            return {account_id:name,currency:a.currency,integrity_status:"PARTIAL",
              integrity_note:"Ledger entries are not yet emitted by the paper-trading lifecycle.",
              discrepancy_count:0,discrepancies:[],starting_capital:a.capital,
              derived_balance:a.capital,ledger:{events:0,net_change:0,mode:"EMPTY",status:"NOT_IMPLEMENTED"},
              trades:{total:0,open:0,closed:0,realized_pnl:0,open_fees:0},
              mode:"PAPER_ONLY",execution_enabled:false};
          },
          createTrade:async(tokenHash,trade,createdAt)=>{
            if(createTradeError) throw new Error(createTradeError);
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            a.trades??=[];
            if(trade.idempotency_key){
              const existing=a.trades.find(t=>t.idempotency_key===trade.idempotency_key);
              if(existing)return {...existing,duplicate:true};
            }
            if(a.trades.some(t=>t.status==="OPEN"&&t.symbol===trade.symbol))throw new Error("An open paper trade already exists for this symbol. Close it before opening another.");
            const row={...trade,status:"OPEN",opened_at:createdAt,fees:trade.quantity*trade.entry_price*trade.fee_bps/10000};
            a.trades.push(row);
            return row;
          },
          closeTrade:async(tokenHash,tradeId,exitPrice,feeBps,closedAt)=>{
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            const trade=(a.trades??[]).find(t=>t.trade_id===tradeId&&t.status==="OPEN");
            if(!trade)return {error:"TRADE_NOT_OPEN"};
            const gross=(exitPrice-trade.entry_price)*trade.quantity*(trade.side==="BUY"?1:-1);
            const fees=(trade.entry_price+exitPrice)*trade.quantity*feeBps/10000;
            Object.assign(trade,{status:"CLOSED",closed_at:closedAt,exit_price:exitPrice,fees,realized_pnl:gross-fees});
            a.notifications??=[];
            a.notifications.unshift({notification_id:"closed:"+tradeId,event_type:"TRADE_CLOSED",trade_id:tradeId,
              title:"موقعیت آزمایشی بسته شد",message:trade.symbol+" • سود/زیان: "+(gross-fees).toFixed(2),
              realized_pnl:gross-fees,created_at:closedAt,metadata:{}});
            return {trade_id:tradeId,status:"CLOSED",exit_price:exitPrice,realized_pnl:gross-fees,fees,closed_at:closedAt};
          },
          monitorTrades:async(tokenHash,symbol,candle,feeBps,checkedAt)=>{
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            a.trades??=[];
            const results=[];
            for(const trade of a.trades.filter(t=>t.status==="OPEN"&&t.symbol===symbol)){
              if(trade.last_checked_at&&trade.last_checked_at>=candle.timestamp){results.push({trade_id:trade.trade_id,status:"UNCHANGED"});continue;}
              const buy=trade.side==="BUY",stopHit=buy?candle.low<=trade.stop_loss:candle.high>=trade.stop_loss;
              const targetHit=buy?candle.high>=trade.take_profit:candle.low<=trade.take_profit;
              let exit=null,reason=null;
              if(stopHit){reason="STOP_LOSS";exit=buy&&candle.open<trade.stop_loss?candle.open:!buy&&candle.open>trade.stop_loss?candle.open:trade.stop_loss;}
              else if(targetHit){reason="TAKE_PROFIT";exit=trade.take_profit;}
              trade.last_checked_at=candle.timestamp;
              if(exit!==null){
                const gross=(exit-trade.entry_price)*trade.quantity*(buy?1:-1);
                const exitFee=exit*trade.quantity*feeBps/10000,fees=trade.fees+exitFee;
                Object.assign(trade,{status:"CLOSED",closed_at:checkedAt,exit_price:exit,fees,realized_pnl:gross-fees});
                results.push({trade_id:trade.trade_id,status:"CLOSED",exit_price:exit,realized_pnl:gross-fees,exit_reason:reason});
              }else results.push({trade_id:trade.trade_id,status:"OPEN"});
            }
            return {checked_candle_at:candle.timestamp,processed:results.length,closed:results.filter(x=>x.status==="CLOSED").length,results,execution_enabled:false};
          },
          monitorTrades:async(tokenHash,symbol,candle,feeBps,checkedAt)=>{
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            a.trades??=[];
            const results=[];
            for(const trade of a.trades.filter(t=>t.status==="OPEN"&&t.symbol===symbol)){
              if(trade.last_checked_at&&trade.last_checked_at>=candle.timestamp){results.push({trade_id:trade.trade_id,status:"UNCHANGED"});continue;}
              const buy=trade.side==="BUY",stopHit=buy?candle.low<=trade.stop_loss:candle.high>=trade.stop_loss;
              const targetHit=buy?candle.high>=trade.take_profit:candle.low<=trade.take_profit;
              let exit=null,reason=null;
              if(stopHit){reason="STOP_LOSS";exit=buy&&candle.open<trade.stop_loss?candle.open:!buy&&candle.open>trade.stop_loss?candle.open:trade.stop_loss;}
              else if(targetHit){reason="TAKE_PROFIT";exit=trade.take_profit;}
              trade.last_checked_at=candle.timestamp;
              if(exit!==null){
                const gross=(exit-trade.entry_price)*trade.quantity*(buy?1:-1);
                const exitFee=exit*trade.quantity*feeBps/10000,fees=trade.fees+exitFee;
                Object.assign(trade,{status:"CLOSED",closed_at:checkedAt,exit_price:exit,fees,realized_pnl:gross-fees});
                results.push({trade_id:trade.trade_id,status:"CLOSED",exit_price:exit,realized_pnl:gross-fees,exit_reason:reason});
              }else results.push({trade_id:trade.trade_id,status:"OPEN"});
            }
            return {checked_candle_at:candle.timestamp,processed:results.length,closed:results.filter(x=>x.status==="CLOSED").length,results,execution_enabled:false};
          },
          monitorTradesInternal(symbol,candleInput,feeBps,checkedAt){
            const a=accounts.get(name);
            if(!a)return null;
            if(typeof symbol!=="string"||!/^[A-Z0-9_-]{1,20}$/.test(symbol))
              throw new Error("INVALID_MONITOR_SYMBOL");
            if(typeof feeBps!=="number"||!Number.isFinite(feeBps)||feeBps<0||feeBps>1000)
              throw new Error("INVALID_MONITOR_FEE");
            if(typeof checkedAt!=="string"||!Number.isFinite(Date.parse(checkedAt)))
              throw new Error("INVALID_MONITOR_CHECK_TIME");
            const candles=Array.isArray(candleInput)?candleInput:[candleInput];
            if(!candles.length)throw new Error("NO_COMPLETED_CANDLES");
            for(const candle of candles){
              const values=[candle?.open,candle?.high,candle?.low,candle?.close];
              if(!Number.isFinite(Date.parse(candle?.timestamp))||
                !values.every(v=>typeof v==="number"&&Number.isFinite(v)&&v>0)||
                candle.high<Math.max(candle.open,candle.close)||
                candle.low>Math.min(candle.open,candle.close)||candle.high<candle.low)
                throw new Error("INVALID_MONITOR_CANDLE");
            }
            const results=[];
            for(const trade of (a.trades??[]).filter(t=>t.status==="OPEN"&&t.symbol===symbol)){
              for(const candle of candles){
                if(Date.parse(candle.timestamp)<=Date.parse(trade.opened_at))continue;
                if(trade.last_checked_at&&trade.last_checked_at>=candle.timestamp)continue;
                const buy=trade.side==="BUY";
                const stop=buy?candle.low<=trade.stop_loss:candle.high>=trade.stop_loss;
                const target=buy?candle.high>=trade.take_profit:candle.low<=trade.take_profit;
                let exit=null,reason=null;
                if(stop){reason="STOP_LOSS";exit=buy&&candle.open<trade.stop_loss?candle.open:!buy&&candle.open>trade.stop_loss?candle.open:trade.stop_loss;}
                else if(target){reason="TAKE_PROFIT";exit=trade.take_profit;}
                trade.last_checked_at=candle.timestamp;
                if(exit!==null){
                  const gross=(exit-trade.entry_price)*trade.quantity*(buy?1:-1);
                  const exitFee=exit*trade.quantity*feeBps/10000,fees=trade.fees+exitFee;
                  Object.assign(trade,{status:"CLOSED",closed_at:checkedAt,exit_price:exit,fees,realized_pnl:gross-fees});
                  a.notifications??=[];
                  a.notifications.unshift({notification_id:"closed:"+trade.trade_id,event_type:"TRADE_CLOSED",trade_id:trade.trade_id,
                    title:reason==="STOP_LOSS"?"موقعیت با حد ضرر بسته شد":"موقعیت با حد سود بسته شد",
                    message:trade.symbol+" • سود/زیان: "+(gross-fees).toFixed(2),realized_pnl:gross-fees,created_at:checkedAt,metadata:{}});
                  results.push({trade_id:trade.trade_id,status:"CLOSED",exit_price:exit,realized_pnl:gross-fees,exit_reason:reason});
                  break;
                }
              }
            }
            return {processed:results.length,closed:results.filter(x=>x.status==="CLOSED").length,
              checked_candle_at:candles.at(-1)?.timestamp,results,execution_enabled:false};
          },
          getStrategyAttribution:async(tokenHash)=>{
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            const rows=(a.trades??[]).filter(x=>x.status==="CLOSED");
            const grouped=new Map();
            for(const trade of rows){
              const key=(trade.strategy_id||"UNATTRIBUTED")+"|"+(trade.signal_type||"UNATTRIBUTED");
              const g=grouped.get(key)||{strategy_id:trade.strategy_id||"UNATTRIBUTED",
                signal_type:trade.signal_type||"UNATTRIBUTED",closed_trades:0,wins:0,losses:0,net_pnl:0,fees:0,gross_profit:0,gross_loss:0};
              const pnl=Number(trade.realized_pnl||0);g.closed_trades++;g.net_pnl+=pnl;g.fees+=Number(trade.fees||0);
              if(pnl>0){g.wins++;g.gross_profit+=pnl;}else if(pnl<0){g.losses++;g.gross_loss-=pnl;}
              grouped.set(key,g);
            }
            const groups=[...grouped.values()].map(g=>({...g,win_rate_pct:g.closed_trades?g.wins/g.closed_trades*100:0,
              profit_factor:g.gross_loss?g.gross_profit/g.gross_loss:null,expectancy:g.closed_trades?g.net_pnl/g.closed_trades:0,
              sample_quality:g.closed_trades>=20?"MINIMUM_SAMPLE_MET":"INSUFFICIENT_SAMPLE",
              risk_guidance:g.closed_trades>=20&&(g.net_pnl<0||g.wins/g.closed_trades<0.35)?"CONSIDER_HALF_RISK":"NO_AUTOMATIC_CHANGE"}));
            const total=rows.length,attributed=rows.filter(x=>x.strategy_id).length;
            return {groups,total_closed_trades:total,attributed_closed_trades:attributed,
              unattributed_closed_trades:total-attributed,minimum_sample_for_guidance:20,
              guidance_policy:"Advisory only; no automatic risk changes.",mode:"PAPER_ONLY",execution_enabled:false};
          },
          listTrades:async(tokenHash)=>{
            const a=accounts.get(name);
            return !a||a.tokenHash!==tokenHash?null:(a.trades??[]);
          },
          listNotifications:async(tokenHash)=>{
            const a=accounts.get(name);
            return !a||a.tokenHash!==tokenHash?null:(a.notifications??[]);
          },
          getDailyReport:async(tokenHash,day)=>{
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            const rows=(a.trades??[]).filter(t=>t.status==="CLOSED"&&t.closed_at?.slice(0,10)===day);
            return {date:day,timezone:"UTC",closed_trades:rows.length,wins:rows.filter(t=>t.realized_pnl>0).length,
              losses:rows.filter(t=>t.realized_pnl<0).length,realized_pnl:rows.reduce((sum,t)=>sum+(t.realized_pnl||0),0),
              fees:rows.reduce((sum,t)=>sum+(t.fees||0),0),mode:"PAPER_ONLY",execution_enabled:false};
          },
          getPerformanceReport:async(tokenHash,period,asOf)=>{
            const a=accounts.get(name);
            if(!a||a.tokenHash!==tokenHash)return null;
            const days=period==="month"?30:7,start=new Date(Date.parse(asOf+"T00:00:00.000Z")-(days-1)*86400000).toISOString().slice(0,10);
            const rows=(a.trades??[]).filter(t=>t.status==="CLOSED"&&t.closed_at>=start+"T00:00:00.000Z"&&t.closed_at.slice(0,10)<=asOf);
            const wins=rows.filter(t=>t.realized_pnl>0),losses=rows.filter(t=>t.realized_pnl<0);
            const grossProfit=wins.reduce((s,t)=>s+t.realized_pnl,0),grossLoss=losses.reduce((s,t)=>s-t.realized_pnl,0);
            const net=rows.reduce((s,t)=>s+t.realized_pnl,0);
            return {period,timezone:"UTC",start_date:start,end_date:asOf,starting_balance:10000,ending_balance:10000+net,
              closed_trades:rows.length,wins:wins.length,losses:losses.length,win_rate_pct:rows.length?wins.length/rows.length*100:0,
              net_pnl:net,fees:rows.reduce((s,t)=>s+t.fees,0),gross_profit:grossProfit,gross_loss:grossLoss,
              profit_factor:grossLoss?grossProfit/grossLoss:null,average_win:wins.length?grossProfit/wins.length:0,
              average_loss:losses.length?grossLoss/losses.length:0,expectancy:rows.length?net/rows.length:0,
              max_drawdown:0,max_drawdown_pct:0,equity_curve:[{date:asOf,balance:10000+net,daily_pnl:net}],
              mode:"PAPER_ONLY",execution_enabled:false};
          }
        };
      }
    }
  };
}

test("paper account creation returns a one-time bearer token and virtual balance",async()=>{
  const env=paperAccountEnv();
  const response=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.10"},
    body:JSON.stringify({starting_capital:12500,currency:"USD"})
  }),env);
  const body=await response.json();
  assert.equal(response.status,201);
  assert.equal(body.starting_capital,12500);
  assert.equal(body.balance,12500);
  assert.equal(body.currency,"USD");
  assert.equal(body.execution_enabled,false);
  assert.equal(body.trading_enabled,false);
  assert.equal(body.token_type,"Bearer");
  assert.equal(body.access_token.length,64);
  const summary=await worker.fetch(new Request(
    "https://unit.test/v1/paper/accounts/"+body.account_id,
    {headers:{authorization:"Bearer "+body.access_token}}
  ),env);
  const account=await summary.json();
  assert.equal(summary.status,200);
  assert.equal(account.account_id,body.account_id);
  assert.equal(account.balance,12500);
});

test("rejects duplicate open positions for the same symbol without idempotency collision",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.91"},
    body:JSON.stringify({starting_capital:10000,currency:"USD"})
  }),env);
  const account=await created.json();
  const headers={authorization:"Bearer "+account.access_token,"content-type":"application/json"};
  const url="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const payload={symbol:"XAUUSD",side:"BUY",quantity:0.01,entry_price:2000,
    stop_loss:1990,take_profit:2020,idempotency_key:"duplicate-test-001"};
  const first=await worker.fetch(new Request(url,{method:"POST",headers,body:JSON.stringify(payload)}),env);
  assert.equal(first.status,201);
  const second=await worker.fetch(new Request(url,{method:"POST",headers,body:JSON.stringify({...payload,idempotency_key:"duplicate-test-002"})}),env);
  assert.equal(second.status,409);
  assert.match((await second.json()).error,/open paper trade already exists/i);
});
test("paper API maps aggregate risk guard rejection to HTTP 409",async()=>{
  const env=paperAccountEnv({createTradeError:"TOTAL_OPEN_RISK_LIMIT_EXCEEDED"});
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.89"},
    body:JSON.stringify({starting_capital:10000,currency:"USD"})
  }),env);
  const account=await created.json();
  const response=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+
    account.account_id+"/trades",{
      method:"POST",headers:{authorization:"Bearer "+account.access_token,"content-type":"application/json"},
      body:JSON.stringify({symbol:"EURUSD",side:"BUY",quantity:1,entry_price:100,
        stop_loss:90,take_profit:120,idempotency_key:"aggregate-api-003"})
    }),env);
  assert.equal(response.status,409);
  assert.equal((await response.json()).error,"TOTAL_OPEN_RISK_LIMIT_EXCEEDED");
});

test("strategy attribution requires explicit metadata and returns advisory-only risk guidance",async()=>{
  const env=paperAccountEnv();
  const candleTime=Date.now()-60_000;
  const signalId="xau:latest:"+String(9999999999999-candleTime).padStart(13,"0");
  const archivedSignal={signal:"BUY",symbol:"xau",market_data_status:"LIVE",
    execution_enabled:false,archive_source:"validated completed OHLC multi-timeframe evaluation",
    last_candle_at:new Date(candleTime).toISOString(),recorded_at:new Date().toISOString(),
    confidence:85,entry:2000,stop_loss:1990,take_profit:2020,archive_key:signalId,
    signal_quality:{status:"PASSED"},
    signal_stability:{status:"CONFIRMED",confirmed:true,confirmations:2,required_confirmations:2},
    market_sources:["15m","60m","1d"].map(interval=>({interval,source_quality:"CONVERGED",
      data_quality:{status:"CLEAN"},source_consensus:{status:"CONVERGED",
       latest_timestamp_match:true,overlap_candles:3,max_ohlc_spread_pct:0.2}}))};
  const signalRecords=new Map([[signalId,archivedSignal]]);
  env.SIGNAL_HISTORY={get:async key=>signalRecords.get(key)||null,
    list:async({prefix,limit})=>({keys:[...signalRecords.keys()].filter(key=>key.startsWith(prefix))
      .sort().slice(0,limit).map(name=>({name}))})};
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.88"},
    body:JSON.stringify({starting_capital:10000,currency:"USD"})
  }),env);
  const account=await created.json();
  const headers={authorization:"Bearer "+account.access_token,"content-type":"application/json"};
  const opened=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/trades",{
    method:"POST",headers,body:JSON.stringify({symbol:"XAUUSD",side:"BUY",quantity:0.01,
      entry_price:2000,stop_loss:1990,take_profit:2020,strategy_id:"EMA20_50",
      signal_id:signalId,signal_type:"BUY",idempotency_key:"strategy-test-001"})
  }),env);
  assert.equal(opened.status,201);
  const trade=await opened.json();
  assert.equal(trade.strategy_id,"EMA20_50");
  assert.equal(trade.signal_id,signalId);
  await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+
    "/trades/"+trade.trade_id+"/close",{method:"POST",headers,body:JSON.stringify({exit_price:2010})}),env);
  const response=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+
    account.account_id+"/analytics/strategy",{headers}),env);
  const body=await response.json();
  assert.equal(response.status,200,JSON.stringify(body));
  assert.equal(body.total_closed_trades,1);
  assert.equal(body.attributed_closed_trades,1);
  assert.equal(body.groups[0].strategy_id,"EMA20_50");
  assert.equal(body.groups[0].signal_type,"BUY");
  assert.equal(body.groups[0].sample_quality,"INSUFFICIENT_SAMPLE");
  assert.equal(body.groups[0].risk_guidance,"NO_AUTOMATIC_CHANGE");
  assert.equal(body.execution_enabled,false);
  const denied=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+
    account.account_id+"/analytics/strategy",{headers:{authorization:"Bearer "+"a".repeat(64)}}),env);
  assert.equal(denied.status,404);
});

test("paper trade closure creates authenticated in-app notification and daily PnL report",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.77"},
    body:JSON.stringify({starting_capital:10000,currency:"USD"})
  }),env);
  const account=await created.json();
  const headers={authorization:"Bearer "+account.access_token,"content-type":"application/json"};
  const opened=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/trades",{
    method:"POST",headers,body:JSON.stringify({symbol:"XAUUSD",side:"BUY",quantity:0.01,
      entry_price:2000,stop_loss:1990,take_profit:2020,idempotency_key:"notify-test-001"})
  }),env);
  const trade=await opened.json();
  assert.equal(opened.status,201);
  const closed=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+
    "/trades/"+trade.trade_id+"/close",{method:"POST",headers,body:JSON.stringify({exit_price:2010})}),env);
  assert.equal(closed.status,200);
  const notifications=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+
    account.account_id+"/notifications",{headers}),env);
  const notificationBody=await notifications.json();
  assert.equal(notifications.status,200);
  assert.equal(notificationBody.notifications.length,1);
  assert.equal(notificationBody.notifications[0].trade_id,trade.trade_id);
  const day=notificationBody.notifications[0].created_at.slice(0,10);
  const report=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+
    account.account_id+"/report/daily?date="+day,{headers}),env);
  const reportBody=await report.json();
  assert.equal(report.status,200);
  assert.equal(reportBody.closed_trades,1);
  assert.equal(reportBody.wins,1);
  assert.equal(reportBody.execution_enabled,false);
  const performance=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+
    account.account_id+"/report/performance?period=week&date="+day,{headers}),env);
  const performanceBody=await performance.json();
  assert.equal(performance.status,200);
  assert.equal(performanceBody.period,"week");
  assert.equal(performanceBody.closed_trades,1);
  assert.equal(performanceBody.win_rate_pct,100);
  assert.equal(performanceBody.execution_enabled,false);
  const month=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+
    account.account_id+"/report/performance?period=month&date="+day,{headers}),env);
  assert.equal(month.status,200);
  assert.equal((await month.json()).period,"month");
  const invalid=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+
    account.account_id+"/report/performance?period=year&date="+day,{headers}),env);
  assert.equal(invalid.status,400);
});

test("paper ledger lifecycle uses atomic SQLite transactions and idempotent event keys",()=>{
 const source=readFileSync(new URL("./paper_accounts.js",import.meta.url),"utf8");
 assert.match(source,/transactionSync\(\(\)=>this\._createTradeAtomic/);
 assert.match(source,/transactionSync\(\(\)=>this\._closeTradeAtomic/);
 assert.match(source,/transactionSync\(\(\)=>this\._monitorTradesAtomic/);
 assert.match(source,/ACCOUNT_OPENED:/);
 assert.match(source,/TRADE_OPENED:/);
 assert.match(source,/TRADE_CLOSED:/);
 assert.match(source,/LEDGER_IDEMPOTENCY_CONFLICT/);
 assert.match(source,/LEGACY_BACKFILLED/);
 assert.match(source,/LEDGER_MIGRATION_INCOMPLETE/);
 assert.doesNotMatch(source,/sql\.exec\(["'`]BEGIN TRANSACTION/);
});

test("paper account integrity endpoint is authenticated and read-only",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.10"},
    body:JSON.stringify({starting_capital:12000})
  }),env);
  const account=await created.json();
  const url="https://unit.test/v1/paper/accounts/"+account.account_id+"/integrity";
  const unauthorized=await worker.fetch(new Request(url),env);
  assert.equal(unauthorized.status,401);
  const malformed=await worker.fetch(new Request(url,{
    headers:{authorization:"Bearer "+"short"}
  }),env);
  assert.equal(malformed.status,401);
  const wrongToken=await worker.fetch(new Request(url,{
    headers:{authorization:"Bearer "+"f".repeat(64)}
  }),env);
  assert.equal(wrongToken.status,404);
  const response=await worker.fetch(new Request(url,{
    headers:{authorization:"Bearer "+account.access_token}
  }),env);
  const report=await response.json();
  assert.equal(response.status,200);
  assert.equal(report.integrity_status,"PARTIAL");
  assert.equal(report.ledger.status,"NOT_IMPLEMENTED");
  assert.equal(report.discrepancy_count,0);
  assert.equal(report.derived_balance,12000);
  assert.equal(report.mode,"PAPER_ONLY");
  assert.equal(report.execution_enabled,false);
  assert.equal(report.ledger.events,0);
  assert.equal(env.__accounts.get(account.account_id).trades?.length||0,0);
});

test("paper account integrity endpoint surfaces detected discrepancies without hiding them",async()=>{
  const env=paperAccountEnv({integrityOverride:{
    integrity_status:"NEEDS_REVIEW",discrepancy_count:1,
    discrepancies:[{code:"REALIZED_PNL_MISMATCH",trade_id:"paper-test-1"}],
    ledger:{events:0,status:"NOT_IMPLEMENTED"},mode:"PAPER_ONLY",execution_enabled:false
  }});
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.13"},
    body:JSON.stringify({starting_capital:15000})
  }),env);
  const account=await created.json();
  const response=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/integrity",{
    headers:{authorization:"Bearer "+account.access_token}
  }),env);
  const report=await response.json();
  assert.equal(response.status,200);
  assert.equal(report.integrity_status,"NEEDS_REVIEW");
  assert.equal(report.discrepancy_count,1);
  assert.equal(report.discrepancies[0].code,"REALIZED_PNL_MISMATCH");
  assert.equal(report.execution_enabled,false);
});

test("paper account endpoints reject missing and invalid bearer tokens",async()=>{
  const env=paperAccountEnv();
  const missing=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+"a".repeat(32)),env);
  assert.equal(missing.status,401);
  const invalid=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+"a".repeat(32),
    {headers:{authorization:"Bearer "+"x".repeat(40)}}),env);
  assert.equal(invalid.status,404);
});

test("paper account creation validates JSON number types, currency and per-network limits",async()=>{
  const invalidCapital=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.11"},
    body:JSON.stringify({starting_capital:"10000"})
  }),paperAccountEnv());
  assert.equal(invalidCapital.status,400);
  const invalidCurrency=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.12"},
    body:JSON.stringify({currency:"EUR"})
  }),paperAccountEnv());
  assert.equal(invalidCurrency.status,400);
  const limited=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.13"},
    body:JSON.stringify({})
  }),paperAccountEnv({allow:false}));
  assert.equal(limited.status,429);
});

test("paper account trade journal endpoint requires a valid account token",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.14"},
    body:JSON.stringify({})
  }),env);
  const account=await created.json();
  const response=await worker.fetch(new Request(
    "https://unit.test/v1/paper/accounts/"+account.account_id+"/trades",
    {headers:{authorization:"Bearer "+account.access_token}}
  ),env);
  const body=await response.json();
  assert.equal(response.status,200);
  assert.deepEqual(body.trades,[]);
  assert.equal(body.execution_enabled,false);
});


test("paper trade endpoint validates direction, stores trades and supports idempotency",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.20"},body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const url="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const headers={"content-type":"application/json",authorization:"Bearer "+account.access_token};
  const bad=await worker.fetch(new Request(url,{method:"POST",headers,body:JSON.stringify({symbol:"XAUUSD",side:"BUY",quantity:1,entry_price:2000,stop_loss:2010,take_profit:2040})}),env);
  assert.equal(bad.status,400);
  const payload={symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020,idempotency_key:"order-key-0001"};
  const first=await worker.fetch(new Request(url,{method:"POST",headers,body:JSON.stringify(payload)}),env);
  const firstBody=await first.json();
  assert.equal(first.status,201);
  assert.equal(firstBody.execution_enabled,false);
  assert.equal(firstBody.status,"OPEN");
  const second=await worker.fetch(new Request(url,{method:"POST",headers,body:JSON.stringify(payload)}),env);
  const secondBody=await second.json();
  assert.equal(second.status,201);
  assert.equal(secondBody.trade_id,firstBody.trade_id);
  assert.equal(secondBody.duplicate,true);
  const journal=await worker.fetch(new Request(url,{headers:{authorization:headers.authorization}}),env);
  assert.equal((await journal.json()).trades.length,1);
});

test("paper trade endpoint rejects quantity precision beyond six decimal places",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.201"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const url="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const headers={"content-type":"application/json",authorization:"Bearer "+account.access_token};
  const response=await worker.fetch(new Request(url,{method:"POST",headers,body:JSON.stringify({
    symbol:"XAUUSD",side:"BUY",quantity:0.0000001,entry_price:2000,stop_loss:1990,take_profit:2020
  })}),env);
  assert.equal(response.status,400);
  assert.match((await response.json()).error,/positive numeric values/i);
});

test("paper trade close is authenticated and records realized PnL only in paper mode",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.21"},body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const url="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const headers={"content-type":"application/json",authorization:"Bearer "+account.access_token};
  const opened=await worker.fetch(new Request(url,{method:"POST",headers,body:JSON.stringify({
    symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020
  })}),env);
  const trade=await opened.json();
  const unauthorized=await worker.fetch(new Request(url+"/"+trade.trade_id+"/close",{
    method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({exit_price:2010})
  }),env);
  assert.equal(unauthorized.status,401);
  const closed=await worker.fetch(new Request(url+"/"+trade.trade_id+"/close",{
    method:"POST",headers,body:JSON.stringify({exit_price:2010,fee_bps:5})
  }),env);
  const body=await closed.json();
  assert.equal(closed.status,200);
  assert.equal(body.status,"CLOSED");
  assert.equal(body.execution_enabled,false);
  assert.ok(body.realized_pnl>0);
});


test("repeated manual close does not duplicate realized PnL or notifications",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.22"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const url="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const headers={"content-type":"application/json",authorization:"Bearer "+account.access_token};
  const opened=await worker.fetch(new Request(url,{method:"POST",headers,body:JSON.stringify({
    symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020
  })}),env);
  const trade=await opened.json();
  const closeRequest=()=>new Request(url+"/"+trade.trade_id+"/close",{
    method:"POST",headers,body:JSON.stringify({exit_price:2010,fee_bps:5})
  });
  const first=await worker.fetch(closeRequest(),env);
  const firstBody=await first.json();
  const second=await worker.fetch(closeRequest(),env);
  const secondBody=await second.json();
  assert.equal(first.status,200);
  assert.equal(second.status,409);
  assert.equal(secondBody.error,"TRADE_NOT_OPEN");
  const state=env.__accounts.get(account.account_id);
  assert.equal(state.trades.filter(t=>t.status==="CLOSED").length,1);
  assert.equal(state.notifications.filter(n=>n.trade_id===trade.trade_id).length,1);
  assert.equal(state.trades[0].realized_pnl,firstBody.realized_pnl);
});

test("paper monitor uses fresh XAUS 15m candles and applies stop-first execution",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.44"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const headers={"content-type":"application/json",authorization:"Bearer "+account.access_token};
  const tradeUrl="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const opened=await worker.fetch(new Request(tradeUrl,{method:"POST",headers,body:JSON.stringify({
    symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020
  })}),env);
  assert.equal(opened.status,201);
  const intervalMs=900000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:70},(_,i)=>{
    const close=2000+i*0.01;
    return {timestamp:new Date(lastClosed-(69-i)*intervalMs).toISOString(),open:close,high:close+0.5,low:close-0.5,close};
  });
  const last=candles[candles.length-1];
  last.open=2000;last.high=2025;last.low=1985;last.close=2005;
  env.__accounts.get(account.account_id).trades[0].opened_at=new Date(Date.parse(last.timestamp)-900000).toISOString();
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200,headers:{"content-type":"application/json"}});
  try{
    const response=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/monitor",{
      method:"POST",headers:{authorization:headers.authorization}
    }),env);
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.provider,"XAUS");
    assert.equal(body.market_data_status,"LIVE");
    assert.equal(body.closed,1);
    assert.equal(body.results[0].exit_reason,"STOP_LOSS");
    assert.equal(body.results[0].exit_price,1990);
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});

test("paper monitor uses fresh XAUS 15m candles and applies stop-first execution",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.44"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const headers={"content-type":"application/json",authorization:"Bearer "+account.access_token};
  const tradeUrl="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const opened=await worker.fetch(new Request(tradeUrl,{method:"POST",headers,body:JSON.stringify({
    symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020
  })}),env);
  assert.equal(opened.status,201);
  const intervalMs=900000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:70},(_,i)=>{
    const close=2000+i*0.01;
    return {timestamp:new Date(lastClosed-(69-i)*intervalMs).toISOString(),open:close,high:close+0.5,low:close-0.5,close};
  });
  const last=candles[candles.length-1];
  last.open=2000;last.high=2025;last.low=1985;last.close=2005;
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200,headers:{"content-type":"application/json"}});
  try{
    const response=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/monitor",{
      method:"POST",headers:{authorization:headers.authorization}
    }),env);
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.provider,"XAUS");
    assert.equal(body.market_data_status,"LIVE");
    assert.equal(body.closed,1);
    assert.equal(body.results[0].exit_reason,"STOP_LOSS");
    assert.equal(body.results[0].exit_price,1990);
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});

test("manual paper monitor does not update positions when XAUS feed is unavailable",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.79"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response("upstream unavailable",{status:503});
  try{
    const response=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/monitor",{
      method:"POST",headers:{authorization:"Bearer "+account.access_token}
    }),env);
    const body=await response.json();
    assert.equal(response.status,502);
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.execution_enabled,false);
    assert.equal(env.__accounts.get(account.account_id).trades?.length||0,0);
  }finally{globalThis.fetch=originalFetch;}
});

test("manual paper monitor preserves positions during outage and resumes on fresh continuous feed",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.81"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const headers={"content-type":"application/json",authorization:"Bearer "+account.access_token};
  const tradeUrl="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const opened=await worker.fetch(new Request(tradeUrl,{method:"POST",headers,body:JSON.stringify({
    symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020
  })}),env);
  assert.equal(opened.status,201);
  const trade=env.__accounts.get(account.account_id).trades[0];
  const intervalMs=900000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:70},(_,i)=>{
    const close=2000+i*.01;
    return {timestamp:new Date(lastClosed-(69-i)*intervalMs).toISOString(),open:close,high:close+.5,low:close-.5,close};
  });
  trade.opened_at=new Date(Date.parse(candles.at(-1).timestamp)-intervalMs).toISOString();
  const originalFetch=globalThis.fetch;
  try {
    globalThis.fetch=async()=>new Response("upstream unavailable",{status:503});
    const unavailable=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/monitor",{
      method:"POST",headers:{authorization:headers.authorization}
    }),env);
    const unavailableBody=await unavailable.json();
    assert.equal(unavailable.status,502);
    assert.equal(unavailableBody.status,"UNAVAILABLE");
    assert.equal(trade.status,"OPEN");
    assert.equal(trade.last_checked_at,undefined);
    assert.equal(env.__accounts.get(account.account_id).notifications?.length||0,0);

    globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200});
    const recovered=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/monitor",{
      method:"POST",headers:{authorization:headers.authorization}
    }),env);
    const recoveredBody=await recovered.json();
    assert.equal(recovered.status,200,JSON.stringify(recoveredBody));
    assert.equal(recoveredBody.market_data_status,"LIVE");
    assert.equal(recoveredBody.closed,0);
    assert.equal(trade.status,"OPEN");
    assert.equal(trade.last_checked_at,candles.at(-1).timestamp);
    assert.equal(recoveredBody.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;}
});

test("manual paper monitor blocks gapped live candles without changing positions",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.82"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const headers={"content-type":"application/json",authorization:"Bearer "+account.access_token};
  const opened=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/trades",{
    method:"POST",headers,body:JSON.stringify({
      symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020
    })
  }),env);
  assert.equal(opened.status,201);
  const trade=env.__accounts.get(account.account_id).trades[0];
  const intervalMs=900000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:70},(_,i)=>{
    const close=2000+i*.01;
    return {timestamp:new Date(lastClosed-(69-i)*intervalMs).toISOString(),open:close,high:close+.5,low:close-.5,close};
  });
  trade.opened_at=new Date(Date.parse(candles.at(-1).timestamp)-intervalMs).toISOString();
  candles.splice(30,1);
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200});
  try {
    const response=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/monitor",{
      method:"POST",headers:{authorization:headers.authorization}
    }),env);
    const body=await response.json();
    assert.equal(response.status,502);
    assert.equal(body.status,"UNAVAILABLE");
    assert.match(body.error,/continuous XAUS 15m candles/i);
    assert.equal(trade.status,"OPEN");
    assert.equal(trade.last_checked_at,undefined);
    assert.equal(env.__accounts.get(account.account_id).notifications?.length||0,0);
  } finally {globalThis.fetch=originalFetch;}
});

test("paper monitor processes each completed candle only once",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.77"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const headers={authorization:"Bearer "+account.access_token};
  const opened=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/trades",{
    method:"POST",headers:{"content-type":"application/json",...headers},
    body:JSON.stringify({symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020})
  }),env);
  assert.equal(opened.status,201);
  const intervalMs=900000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:70},(_,i)=>{
    const close=2000+i*.01;
    return {timestamp:new Date(lastClosed-(69-i)*intervalMs).toISOString(),
      open:close,high:close+.5,low:close-.5,close};
  });
  env.__accounts.get(account.account_id).trades[0].opened_at=
    new Date(Date.parse(candles.at(-1).timestamp)-intervalMs).toISOString();
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200});
  try{
    const request=()=>new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/monitor",{
      method:"POST",headers
    });
    const first=await (await worker.fetch(request(),env)).json();
    const second=await (await worker.fetch(request(),env)).json();
    assert.equal(first.processed,1);
    assert.equal(first.results[0].status,"OPEN");
    assert.equal(second.processed,1);
    assert.equal(second.results[0].status,"UNCHANGED");
    assert.equal(second.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});

test("paper account monitor rejects malformed OHLC values before updating positions",async()=>{
  const env=paperAccountEnv();
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.78"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const accountDO=env.PAPER_ACCOUNTS.getByName(account.account_id);
  const malformed={timestamp:new Date().toISOString(),open:2000,high:1990,low:1980,close:2005};
  assert.throws(()=>accountDO.monitorTradesInternal("XAUUSD",malformed,5,new Date().toISOString()),
    /INVALID_MONITOR_CANDLE/);
  assert.equal(env.__accounts.get(account.account_id).trades?.length||0,0);
});

test("scheduled monitor checks every registered paper account using fresh completed XAUS candle",async()=>{
  const statusStore=new Map();
  const env=paperAccountEnv();
  env.SIGNAL_HISTORY={put:async(key,value)=>statusStore.set(key,JSON.parse(value)),
    get:async(key)=>statusStore.get(key)||null};
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.55"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const tradeUrl="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const opened=await worker.fetch(new Request(tradeUrl,{method:"POST",
    headers:{"content-type":"application/json",authorization:"Bearer "+account.access_token},
    body:JSON.stringify({symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020})
  }),env);
  assert.equal(opened.status,201);
  const scheduledAt=Date.parse("2026-12-02T15:00:00Z");
  const originalNow=Date.now;
  Date.now=()=>scheduledAt;
  const intervalMs=900000,lastClosed=Math.floor(Date.now()/intervalMs)*intervalMs-intervalMs;
  const candles=Array.from({length:70},(_,i)=>{
    const close=2000+i*.01;
    return {timestamp:new Date(lastClosed-(69-i)*intervalMs).toISOString(),open:close,high:close+.5,low:close-.5,close};
  });
  Object.assign(candles.at(-1),{open:2000,high:2005,low:1985,close:1995});
  env.__accounts.get(account.account_id).trades[0].opened_at=new Date(Date.parse(candles.at(-1).timestamp)-900000).toISOString();
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response(JSON.stringify(xausChartFixture(candles)),{status:200});
  try{
    const result=await worker.scheduled({cron:"*/5 * * * *",scheduledTime:scheduledAt},env);
    assert.equal(result.status,"OK");
    assert.equal(result.accounts_checked,1);
    assert.equal(result.closed_trades,1,JSON.stringify(result));
    assert.equal(result.provider,"XAUS");
    assert.equal(result.execution_enabled,false);
    assert.equal(statusStore.get("paper-monitor:latest").status,"OK");
    const statusResponse=await worker.fetch(new Request("https://unit.test/v1/paper/monitor/status"),env);
    const statusBody=await statusResponse.json();
    assert.equal(statusResponse.status,200);
    assert.equal(statusBody.status,"OK");
    assert.equal(statusBody.monitor.closed_trades,1);
    assert.equal(statusBody.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("scheduled paper monitor persists classified provider failures without touching paper positions",async()=>{
  const statusStore=new Map();
  const env=paperAccountEnv();
  env.SIGNAL_HISTORY={put:async(key,value)=>statusStore.set(key,JSON.parse(value)),
    get:async(key)=>statusStore.get(key)||null};
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.57"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  assert.equal(created.status,201);
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response("upstream unavailable",{status:503});
  try{
    await assert.rejects(
      worker.scheduled({cron:"*/5 * * * *",scheduledTime:Date.parse("2026-11-27T21:00:00Z")},env),
      /XAUS unavailable:.*BIQUOTE fallback unavailable:/
    );
    const status=statusStore.get("paper-monitor:latest");
    assert.equal(status.status,"ERROR");
    assert.deepEqual(status.provider_failures.map(item=>item.provider),["XAUS","BIQUOTE"]);
    assert.deepEqual(status.provider_failures.map(item=>item.failure_class),["PROVIDER_UNAVAILABLE","PROVIDER_UNAVAILABLE"]);
    assert.equal(status.execution_enabled,false);
    assert.equal(env.__accounts.size,1);
  }finally{globalThis.fetch=originalFetch;}
});

test("scheduled paper monitor records estimated weekend closure without fetching stale candles or changing open positions",async()=>{
  const statusStore=new Map();
  const env=paperAccountEnv();
  env.SIGNAL_HISTORY={put:async(key,value)=>statusStore.set(key,JSON.parse(value)),
    get:async(key)=>statusStore.get(key)||null};
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.56"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const opened=await worker.fetch(new Request("https://unit.test/v1/paper/accounts/"+account.account_id+"/trades",{
    method:"POST",headers:{"content-type":"application/json",authorization:"Bearer "+account.access_token},
    body:JSON.stringify({symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020})
  }),env);
  assert.equal(opened.status,201);
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>{throw new Error("provider fetch must not run during estimated weekend closure");};
  try{
    const scheduledAt=Date.parse("2026-11-28T12:00:00Z");
    const result=await worker.scheduled({cron:"*/5 * * * *",scheduledTime:scheduledAt},env);
    assert.equal(result.status,"MARKET_CLOSED");
    assert.equal(result.market_session.is_weekend_closed_estimate,true);
    assert.equal(result.accounts_checked,0);
    assert.equal(result.execution_enabled,false);
    const state=env.__accounts.get(account.account_id);
    assert.equal(state.trades.length,1);
    assert.equal(state.trades[0].status,"OPEN");
    assert.equal(statusStore.get("paper-monitor:latest").status,"MARKET_CLOSED");
  }finally{globalThis.fetch=originalFetch;}
});

test("Wrangler config preserves signal history and declares SQLite paper accounts",()=>{
  const config=JSON.parse(readFileSync(new URL("./wrangler.jsonc",import.meta.url),"utf8"));
  assert.equal(config.name,"ayyar-smart-trader-api");
  assert.equal(config.main,"worker.js");
  assert.deepEqual(config.triggers.crons,["*/5 * * * *","2 * * * *"]);
  assert.deepEqual(config.kv_namespaces,[{
    binding:"SIGNAL_HISTORY",id:"e3de061386ae467aae8f4d8da1e0e408"
  }]);
  assert.deepEqual(config.durable_objects.bindings,[{
    name:"PAPER_ACCOUNTS",class_name:"PaperAccount"
  }]);
  assert.deepEqual(config.migrations,[{
    tag:"v1-paper-accounts",new_sqlite_classes:["PaperAccount"]
  }]);
});


test("Ayar snapshot reports which TSETMC endpoint failed without exposing quote data",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-endpoint-failure-diagnostics-test")).default;
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("Instrument/GetInstrumentSearch")) return new Response(JSON.stringify({
      instrumentSearch:[{lVal18AFC:"عیار",lVal30:"صندوق سرمایه‌گذاری طلا",insCode:"12345678901234567"}]
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("/BestLimits/")) return new Response("upstream unavailable",{status:503});
    return new Response("{}",{status:200,headers:{"content-type":"application/json"}});
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/snapshot"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"UNAVAILABLE");
    assert.ok(body.failed_endpoints.includes("BestLimits"));
    const failed=body.endpoint_diagnostics.find(item=>item.endpoint==="BestLimits");
    assert.equal(failed.http_status,503);
    assert.equal(failed.error,"HTTP_ERROR");
    assert.equal(body.execution_enabled,false);
    assert.equal(body.price,undefined);
    assert.equal(body.ins_code,undefined);
  } finally { globalThis.fetch=originalFetch; }
});

test("Ayar discovery reports bounded timeout and network-route diagnostics without guessing an instrument code",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-discovery-timeout-diagnostics-test")).default;
  const originalFetch=globalThis.fetch,originalTimeout=AbortSignal.timeout;
  let calls=0;
  const timeoutValues=[];
  AbortSignal.timeout=ms=>{timeoutValues.push(ms);return originalTimeout(ms);};
  globalThis.fetch=async()=>{
    calls++;
    throw new Error("The operation was aborted due to timeout");
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/discovery"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.failure_class,"UPSTREAM_TIMEOUT_OR_NETWORK_ROUTE_BLOCKED");
    assert.equal(body.endpoint_host,"cdn.tsetmc.com");
    assert.equal(body.attempts,2);
    assert.equal(calls,2);
    assert.deepEqual(timeoutValues,[2000,2000]);
    assert.ok(body.elapsed_ms>=0);
    assert.equal(body.ins_code,undefined);
    assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;AbortSignal.timeout=originalTimeout;}
});

test("Ayar discovery normalizes Arabic Yeh and Kaf variants before exact ticker matching",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-discovery-arabic-normalization-test")).default;
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    assert.ok(String(url).includes("Instrument/GetInstrumentSearch"));
    return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عيار",lVal30:"صندوق سرمایه‌گذاری طلا",insCode:"12345678901234567"}]}),{status:200,headers:{"content-type":"application/json"}});
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/discovery"));
    const payload=await response.json();
    assert.equal(response.status,200);
    assert.equal(payload.status,"IDENTIFIED");
    assert.equal(payload.ins_code,"12345678901234567");
    assert.equal(payload.execution_enabled,false);
  } finally { globalThis.fetch=originalFetch; }
});

test("Ayar discovery exposes bounded public search diagnostics when exact ticker is absent",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-discovery-empty-diagnostics-test")).default;
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response(JSON.stringify({instrumentSearch:[
    {lVal18AFC:"طلا",lVal30:"صندوق طلای نمونه",insCode:"12345678901234568"},
    {lVal18AFC:"عیار-۲",lVal30:"صندوق نمونه دیگر",insCode:"12345678901234569"}
  ]}),{status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/discovery"));
    const body=await response.json();
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.reason,"EXACT_SYMBOL_NOT_FOUND");
    assert.equal(body.candidate_count,0);
    assert.equal(body.result_count,2);
    assert.equal(body.sample_rows.length,2);
    assert.equal(body.sample_rows[0].ticker,"طلا");
    assert.equal(body.execution_enabled,false);
    assert.equal(body.ins_code,undefined);
  } finally { globalThis.fetch=originalFetch; }
});

test("Ayar discovery only accepts one exact TSETMC ticker match and never guesses a code",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-discovery-exact-match-test")).default;
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async (url,init)=>{
    assert.ok(String(url).includes("https://cdn.tsetmc.com/api/Instrument/GetInstrumentSearch/"));
    assert.equal(init.headers.referer,"https://www.tsetmc.com/");
    assert.equal(init.headers.origin,"https://www.tsetmc.com");
    return new Response(JSON.stringify({instrumentSearch:[
      {lVal18AFC:"عیار",lVal30:"صندوق سرمایه‌گذاری طلا",insCode:"12345678901234567"},
      {lVal18AFC:"طلا",lVal30:"نماد دیگر",insCode:"12345678901234568"}
    ]}),{status:200,headers:{"content-type":"application/json"}});
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/discovery"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"IDENTIFIED");
    assert.equal(body.ticker,"عیار");
    assert.equal(body.ins_code,"12345678901234567");
    assert.equal(body.execution_enabled,false);
    assert.match(body.next_step,/NAV/);
  } finally { globalThis.fetch=originalFetch; }
});

test("Ayar discovery fails closed when exact TSETMC ticker match is ambiguous",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-discovery-ambiguous-test")).default;
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>new Response(JSON.stringify({instrumentSearch:[
    {lVal18AFC:"عیار",insCode:"12345678901234567"},
    {lVal18AFC:"عیار",insCode:"12345678901234568"}
  ]}),{status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/discovery"));
    const body=await response.json();
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.reason,"AMBIGUOUS_EXACT_SYMBOL_MATCH");
    assert.equal(body.execution_enabled,false);
    assert.equal(body.ins_code,undefined);
  } finally { globalThis.fetch=originalFetch; }
});

test("market snapshot reports PARTIAL instead of LIVE when only some instruments are fresh", async () => {
  const isolatedWorker = (await import("./worker_core.js?partial-market-status-test")).default;
  globalThis.fetch = async () => new Response(JSON.stringify({
    generated_utc:new Date().toISOString(),
    items:[{id:"gold-18k",price:7200000,unit:"IRT",updated_utc:new Date().toISOString(),stale:false}]
  }),{status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"PARTIAL");
    assert.equal(body.live_quotes,0);
    assert.equal(body.reference_quotes,1);
    assert.equal(body.total_quotes,8);
    assert.equal(body.quotes.filter(q=>q.status==="REFERENCE").length,1);
  } finally { globalThis.fetch=originalFetch; }
});


test("market status endpoint exposes accurate partial quote counts", async () => {
  const isolatedWorker=(await import("./worker_core.js?market-status-partial-test")).default;
  globalThis.fetch=async()=>new Response(JSON.stringify({
    generated_utc:new Date().toISOString(),
    items:[{id:"gold-18k",price:7200000,unit:"IRT",updated_utc:new Date().toISOString(),stale:false}]
  }),{status:200,headers:{"content-type":"application/json"}});
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/status"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"PARTIAL");
    assert.equal(body.live_quotes,0);
    assert.equal(body.reference_quotes,1);
    assert.equal(body.total_quotes,8);
  } finally { globalThis.fetch=originalFetch; }
});

test("market status exposes per-symbol and per-source health without exposing prices",async()=>{
  const isolatedWorker=(await import("./worker_core.js?market-status-source-health-test")).default;
  globalThis.fetch=async()=>new Response(JSON.stringify({
    generated_utc:new Date().toISOString(),
    items:freshItems
  }),{status:200,headers:{"content-type":"application/json"}});
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/status"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.quote_health.length,8);
    assert.ok(body.quote_health.every(row=>typeof row.symbol==="string"&&
      ["LIVE","REFERENCE","STALE","UNAVAILABLE"].includes(row.status)&&
      row.signal_eligible===false&&
      !Object.hasOwn(row,"price")&&!Object.hasOwn(row,"credential")));
    assert.equal(body.source_health.length,1);
    assert.equal(body.source_health[0].source,"NerkhAra");
    assert.equal(body.source_health[0].live,0);
    assert.equal(body.source_health[0].reference,7);
    assert.equal(body.source_health[0].unavailable,1);
    assert.equal(body.reference_quotes,7);
    assert.equal(body.execution_enabled,false);
    assert.match(body.note,/does not prove/i);
  }finally{globalThis.fetch=originalFetch;}
});

test("market status endpoint reports zero live quotes when providers fail", async () => {
  const isolatedWorker=(await import("./worker_core.js?market-status-unavailable-test")).default;
  globalThis.fetch=async()=>new Response("upstream unavailable",{status:503});
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/status"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.live_quotes,0);
    assert.equal(body.total_quotes,8);
  } finally { globalThis.fetch=originalFetch; }
});

test("market snapshot recovers immediately after provider outage without serving cached UNAVAILABLE", async () => {
  const isolatedWorker=(await import("./worker_core.js?market-outage-recovery-test")).default;
  let providerCalls=0,spotFallbackCalls=0;
  globalThis.fetch=async url=>{
    if(String(url).includes("xaus.com/api/v1/spot")) {
      spotFallbackCalls++;
      return new Response(JSON.stringify({data_state:{status:"unavailable"}}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    providerCalls++;
    if(providerCalls===1) return new Response("upstream unavailable",{status:503});
    return new Response(JSON.stringify({
      generated_utc:new Date().toISOString(),
      items:freshItems
    }),{status:200,headers:{"content-type":"application/json"}});
  };
  try {
    const first=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/status"));
    const unavailable=await first.json();
    assert.equal(unavailable.status,"UNAVAILABLE");
    assert.equal(unavailable.live_quotes,0);

    const second=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/status"));
    const recovered=await second.json();
    assert.equal(recovered.status,"PARTIAL");
    assert.equal(recovered.live_quotes,0);
    assert.equal(recovered.reference_quotes,7);
    assert.equal(recovered.total_quotes,8);
    assert.equal(providerCalls,2,"primary market provider must be retried after an unavailable snapshot");
    assert.equal(spotFallbackCalls,2,"XAUS spot must be checked on every snapshot, even when NerkhAra recovers");
  } finally { globalThis.fetch=originalFetch; }
});

test("paper account bearer tokens cannot cross account boundaries or leak from read APIs",async()=>{
  const env=paperAccountEnv();
  const create=async(ip)=>worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":ip},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const first=await (await create("192.0.2.101")).json();
  const second=await (await create("192.0.2.102")).json();
  assert.notEqual(first.account_id,second.account_id);
  assert.notEqual(first.access_token,second.access_token);

  const protectedPaths=[
    "",
    "/trades",
    "/integrity",
    "/notifications",
    "/report/daily",
    "/report/performance",
    "/analytics/strategy"
  ];
  for(const suffix of protectedPaths){
    const response=await worker.fetch(new Request(
      "https://unit.test/v1/paper/accounts/"+second.account_id+suffix,
      {headers:{authorization:"Bearer "+first.access_token}}
    ),env);
    assert.equal(response.status,404,"cross-account access must be denied for "+suffix);
    const body=await response.text();
    assert.ok(!body.includes(first.access_token),"bearer token must not appear in error response");
  }

  for(const suffix of protectedPaths){
    const response=await worker.fetch(new Request(
      "https://unit.test/v1/paper/accounts/"+first.account_id+suffix,
      {headers:{authorization:"Bearer "+first.access_token}}
    ),env);
    assert.ok(response.status===200||response.status===400,
      "owner token should reach its resource for "+suffix+" (got "+response.status+")");
    const body=await response.text();
    assert.ok(!body.includes(first.access_token),"bearer token must never be echoed by read APIs");
  }
});



test("BIQUOTE is a validated XAUUSD OHLC fallback when XAUS candle freshness metadata is invalid",async()=>{
  const isolatedWorker=(await import("./worker_core.js?biquote-xau-fallback-test")).default;
  const intervalMs=15*60*1000;
  const currentBucket=Math.floor(Date.now()/intervalMs)*intervalMs;
  const bars=[{openTime:new Date(currentBucket).toISOString(),open:3510,high:3512,low:3509,close:3511,
    volume:0,tickVolume:12,isOpen:true}];
  for(let i=0;i<120;i++){
    const openTime=currentBucket-(i+1)*intervalMs;
    const open=3500+i*0.1,close=open+0.2;
    bars.push({openTime:new Date(openTime).toISOString(),open,high:close+0.1,low:open-0.1,
      close,volume:0,tickVolume:100+i,isOpen:false});
  }
  globalThis.fetch=async(url)=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{status:"stale",as_of:"2020-01-01T00:00:00Z",age_seconds:999999},points:[]}),
        {status:200,headers:{"content-type":"application/json"}});
    if(String(url).includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response(JSON.stringify({symbol:"XAUUSD",interval:"15m",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=15m"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.status,"LIVE");
    assert.equal(body.provider,"BIQUOTE");
    assert.equal(body.candles.length,120);
    assert.equal(body.data_quality.status,"CLEAN");
    assert.equal(body.data_quality.missing_intervals,0);
    assert.ok(body.age_seconds>=0&&body.age_seconds<900);
    assert.equal(body.fallback_reason,"XAUS OHLC provider data state is stale");
    assert.ok(body.candles.every(c=>Number.isFinite(Date.parse(c.timestamp))));
  }finally{globalThis.fetch=originalFetch;}
});

test("BIQUOTE candle endpoint exposes exact gap timestamps without filling missing bars",async()=>{
  const isolatedWorker=(await import("./worker_core.js?biquote-gap-details-test")).default;
  const originalNow=Date.now;
  Date.now=()=>Date.parse("2026-11-25T18:00:00Z");
  const intervalMs=15*60*1000;
  const currentBucket=Math.floor(Date.now()/intervalMs)*intervalMs;
  const bars=[];
  const sessionTime=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",weekday:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
  let removedOpenSessionCandle=false;
  for(let i=0;i<90;i++){
    const openTime=currentBucket-(i+1)*intervalMs;
    const parts=Object.fromEntries(sessionTime.formatToParts(new Date(openTime)).map(part=>[part.type,part.value]));
    if(!removedOpenSessionCandle&&i>=2&&["Mon","Tue","Wed","Thu","Fri"].includes(parts.weekday)&&
       Number(parts.hour)>=10&&Number(parts.hour)<16){removedOpenSessionCandle=true;continue;}
    const open=3500+i*.1,close=open+.2;
    bars.push({openTime:new Date(openTime).toISOString(),open,high:close+.1,low:open-.1,
      close,volume:0,tickVolume:100+i,isOpen:false});
  }
  assert.ok(removedOpenSessionCandle,"fixture must remove a candle during an open XAU session");
  globalThis.fetch=async url=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{status:"stale",as_of:"2020-01-01T00:00:00Z",age_seconds:999999},points:[]}),
        {status:200,headers:{"content-type":"application/json"}});
    if(String(url).includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response(JSON.stringify({symbol:"XAUUSD",interval:"15m",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=15m"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.provider,"BIQUOTE");
    assert.equal(body.status,"PARTIAL");
    assert.equal(body.candles.length,89);
    assert.equal(body.status,"PARTIAL");
    assert.equal(body.data_quality.status,"GAPS_DETECTED");
    assert.equal(body.data_quality.gap_count,1);
    assert.equal(body.data_quality.missing_intervals,1);
    assert.equal(body.analysis_ready,false,"unexpected gaps must block analysis readiness");
    assert.equal(body.data_quality.gaps.length,1);
    assert.equal(Date.parse(body.data_quality.gaps[0].to)-Date.parse(body.data_quality.gaps[0].from),2*intervalMs);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("regular XAUUSD daily maintenance and weekend closures do not count as missing feed data",async()=>{
  const isolatedWorker=(await import("./worker_core.js?biquote-recurring-gap-diagnostics-test")).default;
  const originalNow=Date.now;
  Date.now=()=>Date.parse("2026-11-25T18:00:00Z");
  const intervalMs=15*60*1000,currentBucket=Math.floor(Date.now()/intervalMs)*intervalMs;
  const sessionTime=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",weekday:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
  const bars=[];
  for(let i=0;i<250;i++){
    const openTime=currentBucket-(i+1)*intervalMs;
    const date=new Date(openTime);
    const parts=Object.fromEntries(sessionTime.formatToParts(date).map(part=>[part.type,part.value]));
    const hour=Number(parts.hour),minute=Number(parts.minute);
    const closed=parts.weekday==="Sat"||(parts.weekday==="Sun"&&hour<18)||
      (parts.weekday==="Fri"&&hour>=17)||
      (["Mon","Tue","Wed","Thu"].includes(parts.weekday)&&hour===17);
    if(closed) continue;
    const open=3500+i*.05,close=open+.1;
    bars.push({openTime:date.toISOString(),open,high:close+.1,low:open-.1,
      close,volume:0,tickVolume:100+i,isOpen:false});
  }
  globalThis.fetch=async url=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{status:"stale",as_of:"2020-01-01T00:00:00Z",age_seconds:999999},points:[]}),
        {status:200,headers:{"content-type":"application/json"}});
    if(String(url).includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response(JSON.stringify({symbol:"XAUUSD",interval:"15m",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=15m"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    const diagnostics=body.data_quality.gap_diagnostics;
    assert.equal(body.status,"LIVE");
    assert.equal(body.data_quality.status,"CLEAN");
    assert.ok(body.data_quality.expected_closure_gap_count>0);
    assert.equal(body.data_quality.unexpected_gap_count,0);
    assert.equal(diagnostics.classification,"EXPECTED_MARKET_CLOSURES_ONLY");
    assert.ok(Array.isArray(diagnostics.gap_details));
    assert.ok(diagnostics.gap_details.length>0);
    assert.equal(diagnostics.gap_details[0].classification,"EXPECTED_MARKET_CLOSURE");
    assert.ok(diagnostics.gap_details[0].elapsed_minutes>0);
    const repeated=diagnostics.recurring_windows_utc.find(x=>x.start_time_utc==="21:45"&&x.end_time_utc==="23:00");
    assert.ok(repeated&&repeated.occurrences>=2,JSON.stringify(diagnostics));
    assert.match(diagnostics.note,/remain unclassified and block signal eligibility/i);
    assert.equal(body.execution_enabled,undefined);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("BIQUOTE fallback rejects stale completed candles instead of fabricating a live feed",async()=>{
  const isolatedWorker=(await import("./worker_core.js?biquote-xau-stale-fallback-test")).default;
  const intervalMs=15*60*1000;
  const currentBucket=Math.floor(Date.now()/intervalMs)*intervalMs;
  const bars=[];
  for(let i=0;i<80;i++){
    const openTime=currentBucket-3*60*60*1000-i*intervalMs;
    const open=3500+i*0.1,close=open+0.2;
    bars.push({openTime:new Date(openTime).toISOString(),open,high:close+0.1,low:open-0.1,
      close,volume:0,tickVolume:100+i,isOpen:false});
  }
  globalThis.fetch=async(url)=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{status:"stale",as_of:"2020-01-01T00:00:00Z",age_seconds:999999},points:[]}),
        {status:200,headers:{"content-type":"application/json"}});
    if(String(url).includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response(JSON.stringify({symbol:"XAUUSD",interval:"15m",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=15m"));
    const body=await response.json();
    assert.equal(response.status,502);
    assert.equal(body.status,"UNAVAILABLE");
    assert.match(body.error,/Latest completed BIQUOTE OHLC candle is stale.*last_candle_close_at=.*age_seconds=.*freshness_limit_seconds=/);
    assert.equal(body.execution_enabled,false);
    assert.deepEqual(body.candles,[]);
  }finally{globalThis.fetch=originalFetch;}
});


test("scheduled paper monitor accepts known XAUUSD market closures but still monitors open paper positions",async()=>{
  const statusStore=new Map();
  const env=paperAccountEnv();
  env.SIGNAL_HISTORY={put:async(key,value)=>statusStore.set(key,JSON.parse(value)),
    get:async(key)=>statusStore.get(key)||null};
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.57"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const tradeUrl="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const opened=await worker.fetch(new Request(tradeUrl,{method:"POST",
    headers:{"content-type":"application/json",authorization:"Bearer "+account.access_token},
    body:JSON.stringify({symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1000,take_profit:10000})
  }),env);
  assert.equal(opened.status,201);

  const originalNow=Date.now,originalFetch=globalThis.fetch;
  Date.now=()=>Date.parse("2026-11-25T18:00:00Z");
  const intervalMs=15*60*1000,currentBucket=Math.floor(Date.now()/intervalMs)*intervalMs;
  const sessionTime=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",weekday:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
  const bars=[];
  for(let i=0;i<250;i++){
    const openTime=currentBucket-(i+1)*intervalMs;
    const date=new Date(openTime);
    const parts=Object.fromEntries(sessionTime.formatToParts(date).map(part=>[part.type,part.value]));
    const hour=Number(parts.hour),minute=Number(parts.minute);
    const closed=parts.weekday==="Sat"||(parts.weekday==="Sun"&&hour<18)||
      (parts.weekday==="Fri"&&hour>=17)||
      (["Mon","Tue","Wed","Thu"].includes(parts.weekday)&&hour===17);
    if(closed) continue;
    const open=3500+i*.05,close=open+.1;
    bars.push({openTime:date.toISOString(),open,high:close+.1,low:open-.1,
      close,volume:0,tickVolume:100+i,isOpen:false});
  }
  globalThis.fetch=async url=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{status:"stale",as_of:"2020-01-01T00:00:00Z",age_seconds:999999},points:[]}),
        {status:200,headers:{"content-type":"application/json"}});
    if(String(url).includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response(JSON.stringify({symbol:"XAUUSD",interval:"15m",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const result=await worker.scheduled({cron:"*/5 * * * *",scheduledTime:Date.now()},env);
    const stored=env.__accounts.get(account.account_id).trades[0];
    const status=statusStore.get("paper-monitor:latest");
    assert.equal(result.status,"OK",JSON.stringify(result));
    assert.equal(result.accounts_checked,1,JSON.stringify(result));
    assert.equal(status.status,"OK",JSON.stringify(status));
    assert.equal(stored.status,"OPEN");
    assert.equal(status.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("scheduled paper monitor refuses BIQUOTE candles with gaps and leaves open positions unchanged",async()=>{
  const statusStore=new Map();
  const env=paperAccountEnv();
  env.SIGNAL_HISTORY={put:async(key,value)=>statusStore.set(key,JSON.parse(value)),
    get:async(key)=>statusStore.get(key)||null};
  const created=await worker.fetch(new Request("https://unit.test/v1/paper/accounts",{
    method:"POST",headers:{"content-type":"application/json","cf-connecting-ip":"192.0.2.56"},
    body:JSON.stringify({starting_capital:10000})
  }),env);
  const account=await created.json();
  const tradeUrl="https://unit.test/v1/paper/accounts/"+account.account_id+"/trades";
  const opened=await worker.fetch(new Request(tradeUrl,{method:"POST",
    headers:{"content-type":"application/json",authorization:"Bearer "+account.access_token},
    body:JSON.stringify({symbol:"XAUUSD",side:"BUY",quantity:0.1,entry_price:2000,stop_loss:1990,take_profit:2020})
  }),env);
  assert.equal(opened.status,201);
  const scheduledAt=Date.parse("2026-11-27T21:00:00Z");
  const originalNow=Date.now;
  Date.now=()=>scheduledAt;
  const intervalMs=900000,currentBucket=Math.floor(scheduledAt/intervalMs)*intervalMs;
  const bars=[{openTime:new Date(currentBucket).toISOString(),open:2000,high:2001,low:1999,
    close:2000,volume:0,tickVolume:10,isOpen:true}];
  for(let i=0;i<70;i++){
    if(i===35) continue;
    const openTime=currentBucket-(i+1)*intervalMs;
    const open=2000+i*.01,close=open+.1;
    bars.push({openTime:new Date(openTime).toISOString(),open,high:close+.2,low:open-.2,
      close,volume:0,tickVolume:100+i,isOpen:false});
  }
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async(url)=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{status:"stale",as_of:"2020-01-01T00:00:00Z",age_seconds:999999},points:[]}),
        {status:200,headers:{"content-type":"application/json"}});
    if(String(url).includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response(JSON.stringify({symbol:"XAUUSD",interval:"15m",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    await assert.rejects(
      worker.scheduled({cron:"*/5 * * * *",scheduledTime:Date.parse("2026-11-27T21:00:00Z")},env),
      /candle gap\(s\)/
    );
    const stored=env.__accounts.get(account.account_id).trades[0];
    assert.equal(stored.status,"OPEN");
    assert.equal(statusStore.get("paper-monitor:latest").status,"ERROR");
    assert.match(statusStore.get("paper-monitor:latest").error,/1 unexpected candle gap/);
    assert.equal(statusStore.get("paper-monitor:latest").provider_failures[0].provider,"BIQUOTE");
    assert.equal(statusStore.get("paper-monitor:latest").provider_failures[0].failure_class,"OHLC_DATA_QUALITY_REJECTED");
    assert.equal(statusStore.get("paper-monitor:latest").data_quality_diagnostics.unexpected_gap_count,1);
    assert.equal(statusStore.get("paper-monitor:latest").data_quality_diagnostics.unexpected_missing_intervals,1);
    assert.equal(statusStore.get("paper-monitor:latest").execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});


test("candle endpoint rejects fresh but insufficient BIQUOTE history instead of reporting LIVE",async()=>{
  const isolatedWorker=(await import("./worker_core.js?biquote-insufficient-history-test")).default;
  const intervalMs=15*60*1000;
  const currentBucket=Math.floor(Date.now()/intervalMs)*intervalMs;
  const bars=[];
  for(let i=0;i<59;i++){
    const openTime=currentBucket-(i+1)*intervalMs;
    const open=3500+i*.1,close=open+.2;
    bars.push({openTime:new Date(openTime).toISOString(),open,high:close+.1,
      low:open-.1,close,isOpen:false});
  }
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{status:"stale",as_of:"2020-01-01T00:00:00Z",age_seconds:999999},points:[]}),
        {status:200,headers:{"content-type":"application/json"}});
    if(String(url).includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response(JSON.stringify({symbol:"XAUUSD",interval:"15m",bars}),
        {status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/signals/latest?symbol=xau&interval=15m"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.data_status,"UNVERIFIED");
    assert.equal(body.source_quality,"SINGLE_SOURCE");
    assert.match(body.reason,/attested independent upstream provenance/i);
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});


test("paper trade signal validation rejects expired, superseded, and mismatched archived signals",async()=>{
 const now=Date.now();
 const makeRecord=(time,overrides={})=>{
  const candleAt=new Date(time).toISOString();
  const reverse=String(9999999999999-time).padStart(13,"0");
  const key="xau:latest:"+reverse;
  return {key,record:{signal:"BUY",symbol:"xau",market_data_status:"LIVE",
   execution_enabled:false,archive_source:"validated completed OHLC multi-timeframe evaluation",
   last_candle_at:candleAt,recorded_at:new Date(time+1000).toISOString(),
   confidence:85,entry:4100,stop_loss:4080,take_profit:4140,archive_key:key,
   signal_quality:{status:"PASSED"},
   signal_stability:{status:"CONFIRMED",confirmed:true,confirmations:2,required_confirmations:2},
   market_sources:["15m","60m","1d"].map(interval=>({interval,source_quality:"CONVERGED",
    data_quality:{status:"CLEAN"},source_consensus:{status:"CONVERGED",
     latest_timestamp_match:true,overlap_candles:3,max_ohlc_spread_pct:0.2}})),
   ...overrides}};
 };
 const current=makeRecord(now-60_000);
 const store=new Map([[current.key,current.record]]);
 const kv={get:async key=>store.get(key)||null,
  list:async({prefix,limit})=>({keys:[...store.keys()].filter(k=>k.startsWith(prefix)).sort().slice(0,limit).map(name=>({name}))})};
 const env={SIGNAL_HISTORY:kv};
 const valid=await validateArchivedSignalForTrade(env,current.key,"XAUUSD","BUY",now);
 assert.equal(valid.valid,true,JSON.stringify(valid));
 assert.equal(valid.signal_id,current.key);
 const legacy=makeRecord(now-30_000,{signal_stability:undefined});
 store.set(legacy.key,legacy.record);
 const legacyResult=await validateArchivedSignalForTrade(env,legacy.key,"XAUUSD","BUY",now);
 assert.equal(legacyResult.error,"SIGNAL_NOT_VERIFIED");
 const weakConsensus=makeRecord(now-25_000,{market_sources:current.record.market_sources.map((source,i)=>
   i===0?{...source,source_consensus:{...source.source_consensus,max_ohlc_spread_pct:0.8}}:source)});
 store.set(weakConsensus.key,weakConsensus.record);
 const weakResult=await validateArchivedSignalForTrade(env,weakConsensus.key,"XAUUSD","BUY",now);
 assert.equal(weakResult.error,"SIGNAL_NOT_VERIFIED");
 const wrongSide=await validateArchivedSignalForTrade(env,current.key,"XAUUSD","SELL",now);
 assert.equal(wrongSide.error,"SIGNAL_SIDE_MISMATCH");
 const wrongSymbol=await validateArchivedSignalForTrade(env,current.key,"BTCUSD","BUY",now);
 assert.equal(wrongSymbol.error,"SIGNAL_SYMBOL_MISMATCH");
 const expired=makeRecord(now-62*60_000);
 store.set(expired.key,expired.record);
 const expiredResult=await validateArchivedSignalForTrade(env,expired.key,"XAUUSD","BUY",now);
 assert.equal(expiredResult.error,"SIGNAL_EXPIRED");
 const newer=makeRecord(now-10_000);
 store.set(newer.key,newer.record);
 const superseded=await validateArchivedSignalForTrade(env,current.key,"XAUUSD","BUY",now);
 assert.equal(superseded.error,"SIGNAL_SUPERSEDED");
 const unavailable=await validateArchivedSignalForTrade({},current.key,"XAUUSD","BUY",now);
 assert.equal(unavailable.error,"SIGNAL_HISTORY_UNAVAILABLE");
});


test("multi-timeframe signal is blocked when only one OHLC provider is available", async () => {
  const isolatedWorker=(await import("./worker_core.js?multi-provider-single-source-block-test")).default;
  const intervals={"15m":900,"60m":3600,"1d":86400};
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response("provider unavailable",{status:503});
    if(value.includes("xaus.com/api/v1/chart")){
      const interval=new URL(value).searchParams.get("interval");
      const seconds=intervals[interval];
      const lastClosed=Math.floor(Date.now()/(seconds*1000))*(seconds*1000)-seconds*1000;
      const candles=Array.from({length:80},(_,i)=>{
        const close=2600+i*0.15;
        return {timestamp:new Date(lastClosed-(79-i)*seconds*1000).toISOString(),
          open:close-0.05,high:close+0.2,low:close-0.2,close};
      });
      return new Response(JSON.stringify(xausChartFixture(candles)),{status:200,
        headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected provider URL: "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.signal_quality.status,"BLOCKED");
    assert.equal(body.signal_quality.checks.find(x=>x.id==="all_timeframe_data_quality_and_source_consensus").passed,false);
    for(const interval of ["15m","60m","1d"]){
      assert.equal(body.timeframes[interval].source_quality,"SINGLE_SOURCE");
      assert.equal(body.timeframes[interval].source_consensus.status,"UNCONFIRMED");
      assert.equal(body.timeframes[interval].source_consensus.provider_diagnostics.length,2);
      const xaus=body.timeframes[interval].source_consensus.provider_diagnostics[0];
      const biquote=body.timeframes[interval].source_consensus.provider_diagnostics[1];
      assert.equal(xaus.provider,"XAUS");
      assert.equal(xaus.request_status,"FULFILLED");
      assert.ok(xaus.candle_count>=60);
      assert.equal(typeof xaus.last_candle_at,"string");
      assert.equal(biquote.provider,"BIQUOTE");
      assert.equal(biquote.request_status,"REJECTED");
      assert.equal(biquote.failure_class,"PROVIDER_UNAVAILABLE");
      assert.equal(biquote.candle_count,0);
      assert.equal(biquote.analysis_ready,false);
    }
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});


test("multi-timeframe consensus rejects providers whose latest candle timestamps differ", async () => {
  const isolatedWorker=(await import("./worker_core.js?latest-candle-time-alignment-test")).default;
  const intervals={"15m":900,"60m":3600,"1d":86400};
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const parsed=new URL(String(url));
    const interval=parsed.searchParams.get("interval");
    const seconds=intervals[interval==="1h"?"60m":interval];
    const lastClosed=Math.floor(Date.now()/(seconds*1000))*(seconds*1000)-seconds*1000;
    const candles=Array.from({length:80},(_,i)=>{
      const close=2600+i*.15;
      return {timestamp:new Date(lastClosed-(79-i)*seconds*1000).toISOString(),
        open:close-.05,high:close+.2,low:close-.2,close};
    });
    if(parsed.hostname==="biquote.io"){
      const shifted=candles.slice(0,-1);
      return new Response(JSON.stringify(biquoteFixture(shifted,interval==="1h"?"60m":interval)),
        {status:200,headers:{"content-type":"application/json"}});
    }
    return new Response(JSON.stringify(xausChartFixture(candles)),{status:200,
      headers:{"content-type":"application/json"}});
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.execution_enabled,false);
    for(const interval of ["15m","60m","1d"]){
      assert.equal(body.timeframes[interval].source_quality,"UNCONFIRMED");
      assert.equal(body.timeframes[interval].source_consensus.latest_timestamp_match,false);
      assert.deepEqual(body.timeframes[interval].source_consensus.provider_diagnostics.map(x=>x.provider),["XAUS","BIQUOTE"]);
      assert.notEqual(body.timeframes[interval].source_consensus.provider_diagnostics[0].last_candle_at,
        body.timeframes[interval].source_consensus.provider_diagnostics[1].last_candle_at);
    }
  }finally{globalThis.fetch=originalFetch;}
});


test("multi-timeframe consensus compares all OHLC fields, not only candle closes", async () => {
  const isolatedWorker=(await import("./worker_core.js?full-ohlc-consensus-test")).default;
  const intervals={"15m":900,"60m":3600,"1d":86400};
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const parsed=new URL(String(url));
    const interval=parsed.searchParams.get("interval");
    const seconds=intervals[interval==="1h"?"60m":interval];
    const lastClosed=Math.floor(Date.now()/(seconds*1000))*(seconds*1000)-seconds*1000;
    const candles=Array.from({length:80},(_,i)=>{
      const close=2600+i*.15;
      return {timestamp:new Date(lastClosed-(79-i)*seconds*1000).toISOString(),
        open:close-.05,high:close+.2,low:close-.2,close};
    });
    if(parsed.hostname==="biquote.io"){
      const bars=candles.map((c,i)=>({openTime:c.timestamp,open:c.open,
        high:i>=77?c.high*1.02:c.high,low:c.low,close:c.close,isOpen:false}));
      return new Response(JSON.stringify({symbol:"XAUUSD",
        interval:interval==="60m"?"1h":interval,bars}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    return new Response(JSON.stringify(xausChartFixture(candles)),{status:200,
      headers:{"content-type":"application/json"}});
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.signal,"NO_TRADE");
    for(const interval of ["15m","60m","1d"]){
      assert.equal(body.timeframes[interval].source_quality,"DIVERGENT");
      assert.ok(body.timeframes[interval].source_consensus.max_ohlc_spread_pct>0.5);
    }
  }finally{globalThis.fetch=originalFetch;}
});


test("multi-timeframe consensus rejects a single recent OHLC outlier just above tolerance", async () => {
  const isolatedWorker=(await import("./worker_core.js?single-recent-ohcl-outlier-test")).default;
  const intervals={"15m":900,"60m":3600,"1d":86400};
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const parsed=new URL(String(url));
    const interval=parsed.searchParams.get("interval");
    const seconds=intervals[interval==="1h"?"60m":interval];
    const lastClosed=Math.floor(Date.now()/(seconds*1000))*(seconds*1000)-seconds*1000;
    const candles=Array.from({length:80},(_,i)=>{
      const close=2600+i*.15;
      return {timestamp:new Date(lastClosed-(79-i)*seconds*1000).toISOString(),
        open:close-.05,high:close+.2,low:close-.2,close};
    });
    if(parsed.hostname==="biquote.io"){
      const bars=candles.map((c,i)=>({openTime:c.timestamp,open:c.open,
        high:i===78?c.high*1.0051:c.high,low:c.low,close:c.close,isOpen:false}));
      return new Response(JSON.stringify({symbol:"XAUUSD",
        interval:interval==="60m"?"1h":interval,bars}),
        {status:200,headers:{"content-type":"application/json"}});
    }
    return new Response(JSON.stringify(xausChartFixture(candles)),{status:200,
      headers:{"content-type":"application/json"}});
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.signal,"NO_TRADE");
    assert.equal(body.execution_enabled,false);
    for(const interval of ["15m","60m","1d"]){
      assert.equal(body.timeframes[interval].source_quality,"DIVERGENT");
      assert.ok(body.timeframes[interval].source_consensus.max_ohlc_spread_pct>0.5);
    }
  }finally{globalThis.fetch=originalFetch;}
});

test("XAUS candle age is measured from candle close, matching BIQUOTE semantics", async () => {
  const isolatedWorker=(await import("./worker_core.js?xaus-close-age-semantics-test")).default;
  const intervalMs=15*60*1000;
  const currentBucket=Math.floor(Date.now()/intervalMs)*intervalMs;
  const candles=Array.from({length:80},(_,i)=>{
    const open=3500+i*.1,close=open+.05;
    return {timestamp:new Date(currentBucket-(80-i)*intervalMs).toISOString(),
      open,high:close+.1,low:open-.1,close};
  });
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    if(String(url).includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify(xausChartFixture(candles)),
        {status:200,headers:{"content-type":"application/json"}});
    throw new Error("Unexpected provider URL: "+url);
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/candles?symbol=xau&interval=15m"));
    const body=await response.json();
    const expectedAge=(Date.now()-(Date.parse(candles.at(-1).timestamp)+intervalMs))/1000;
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.provider,"XAUS");
    assert.equal(body.last_candle_close_at,new Date(Date.parse(candles.at(-1).timestamp)+intervalMs).toISOString());
    assert.ok(Math.abs(body.age_seconds-Math.max(0,Math.round(expectedAge)))<=1,
      "age_seconds must be measured from candle close, not candle open");
    assert.equal(body.freshness_limit_seconds,1800);
  }finally{globalThis.fetch=originalFetch;}
});

test("multi-timeframe signal fails closed when either OHLC provider returns a non-positive or non-finite candle field", async () => {
  const intervals={"15m":900,"60m":3600,"1d":86400};
  const originalFetch=globalThis.fetch;
  for (const badProvider of ["XAUS","BIQUOTE"]) {
    const isolatedWorker=(await import("./worker_core.js?invalid-provider-ohlc-"+badProvider.toLowerCase())).default;
    globalThis.fetch=async url=>{
      const parsed=new URL(String(url));
      const interval=parsed.searchParams.get("interval");
      const seconds=intervals[interval==="1h"?"60m":interval];
      const lastClosed=Math.floor(Date.now()/(seconds*1000))*(seconds*1000)-seconds*1000;
      const candles=Array.from({length:80},(_,i)=>{
        const close=2600+i*.15;
        return {timestamp:new Date(lastClosed-(79-i)*seconds*1000).toISOString(),
          open:close-.05,high:close+.2,low:close-.2,close};
      });
      if(parsed.hostname==="biquote.io") {
        const biquoteCandles=candles.map(candle=>({...candle}));
        if (interval==="15m" && badProvider==="BIQUOTE") biquoteCandles[biquoteCandles.length-1].high=0;
        return new Response(JSON.stringify(biquoteFixture(biquoteCandles,interval)),{status:200,
          headers:{"content-type":"application/json"}});
      }
      const xausCandles=candles.map(candle=>({...candle}));
      if (interval==="15m" && badProvider==="XAUS") xausCandles[xausCandles.length-1].high=null;
      return new Response(JSON.stringify(xausChartFixture(xausCandles)),{status:200,
        headers:{"content-type":"application/json"}});
    };
    try {
      const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/signals/multi-timeframe?symbol=xau"));
      const body=await response.json();
      assert.equal(response.status,200,JSON.stringify(body));
      assert.equal(body.signal,"NO_TRADE");
      assert.equal(body.execution_enabled,false);
      assert.ok(body.timeframes,JSON.stringify({badProvider,body}));
      assert.equal(body.timeframes["15m"].source_quality,"SINGLE_SOURCE");
      assert.equal(body.timeframes["15m"].source_consensus.status,"UNCONFIRMED");
      assert.equal(body.signal_quality.status,"BLOCKED");
    } finally {
      globalThis.fetch=originalFetch;
    }
  }
});


test("Ayar market snapshot requires fresh matching quote, NAV, and a valid two-sided order book",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-live-snapshot-validation-test")).default;
  const now=Date.now(),local=new Date(now+210*60*1000);
  const deven=Number(local.getUTCFullYear()+String(local.getUTCMonth()+1).padStart(2,"0")+String(local.getUTCDate()).padStart(2,"0"));
  const heven=Number(String(local.getUTCHours()).padStart(2,"0")+String(local.getUTCMinutes()).padStart(2,"0")+String(local.getUTCSeconds()).padStart(2,"0"));
  const code="12345678901234567",originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("Instrument/GetInstrumentSearch"))
      return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عیار",lVal30:"صندوق عیار",insCode:code}]}),{status:200});
    if(value.includes("ClosingPrice/GetClosingPriceInfo"))
      return new Response(JSON.stringify({closingPriceInfo:{insCode:code,dEven:deven,hEven:heven,pDrCotVal:105000,pClosing:104500,zTotTran:1200,qTotTran5J:777,qTotCap:9000000000,instrumentState:{cEtaval:"A "}}}),{status:200});
    if(value.includes("Fund/GetETFByInsCode"))
      return new Response(JSON.stringify({etf:{insCode:code,deven,hEven:heven,pRedTran:100000,pSubTran:100500}}),{status:200});
    if(value.includes("BestLimits"))
      return new Response(JSON.stringify({bestLimits:[{pd:104900,qd:500,po:105100,qo:600}]}),{status:200});
    if(value.includes("Trade/GetTrade"))
      return new Response(JSON.stringify({trade:[{pTran:105000,qTitTran:10},{pTran:104900,qTitTran:20}]}),{status:200});
    throw new Error("Unexpected TSETMC URL "+value);
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/snapshot"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"LIVE",JSON.stringify(body));
    assert.equal(body.currency_unit,"RIAL");
    assert.equal(body.price,105000);
    assert.equal(body.redemption_nav,100000);
    assert.equal(body.premium_discount_pct,5);
    assert.equal(body.best_bid.price,104900);
    assert.equal(body.best_ask.price,105100);
    assert.equal(body.order_book_spread_bps,19.05);
    assert.equal(body.trade_tape_sample_count,2);
    assert.equal(body.trade_tape_sample_volume,30);
    assert.equal(body.trade_tape_sample_value_rial,3148000);
    assert.equal(body.trade_tape_value_role,"SAMPLE_ONLY_NOT_DAILY_TURNOVER");
    assert.equal(body.provider_reported_qTotCap,9000000000);
    assert.equal(body.provider_reported_qTotCap_role,"UNVERIFIED_NOT_USED_AS_DAILY_TURNOVER");
    assert.equal(body.provider_reported_qTotTran5J,777);
    assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;}
});

test("Ayar TSETMC discovery and market GETs retry one transient network failure",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-transient-retry-test")).default;
  const now=Date.now(),local=new Date(now+210*60*1000);
  const deven=Number(local.getUTCFullYear()+String(local.getUTCMonth()+1).padStart(2,"0")+String(local.getUTCDate()).padStart(2,"0"));
  const heven=Number(String(local.getUTCHours()).padStart(2,"0")+String(local.getUTCMinutes()).padStart(2,"0")+String(local.getUTCSeconds()).padStart(2,"0"));
  const code="12345678901234567",originalFetch=globalThis.fetch,calls=new Map();
  globalThis.fetch=async url=>{
    const value=String(url),count=(calls.get(value)||0)+1;calls.set(value,count);
    if(value.includes("Instrument/GetInstrumentSearch")) {
      if(count===1) throw new TypeError("fetch failed");
      return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عیار",lVal30:"صندوق عیار",insCode:code}]}),{status:200});
    }
    if(value.includes("ClosingPrice/GetClosingPriceInfo")) {
      if(count===1) throw new TypeError("fetch failed");
      return new Response(JSON.stringify({closingPriceInfo:{insCode:code,dEven:deven,hEven:heven,pDrCotVal:105000,pClosing:104500,instrumentState:{cEtaval:"A"}}}),{status:200});
    }
    if(value.includes("Fund/GetETFByInsCode"))
      return new Response(JSON.stringify({etf:{insCode:code,deven,hEven:heven,pRedTran:100000,pSubTran:100500}}),{status:200});
    if(value.includes("BestLimits"))
      return new Response(JSON.stringify({bestLimits:[{pd:104900,qd:500,po:105100,qo:600}]}),{status:200});
    if(value.includes("Trade/GetTrade"))
      return new Response(JSON.stringify({trade:[{pTran:105000,qTitTran:10}]}),{status:200});
    throw new Error("Unexpected TSETMC URL "+value);
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/snapshot"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.status,"LIVE",JSON.stringify(body));
    const discoveryUrl=[...calls.keys()].find(url=>url.includes("Instrument/GetInstrumentSearch"));
    const quoteUrl=[...calls.keys()].find(url=>url.includes("ClosingPrice/GetClosingPriceInfo"));
    assert.equal(calls.get(discoveryUrl),2);
    assert.equal(calls.get(quoteUrl),2);
    assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;}
});

test("Ayar snapshot exposes only validated quote and book as display-only PARTIAL when NAV or tape fails",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-partial-display-test")).default;
  const now=Date.now(),local=new Date(now+210*60*1000);
  const deven=Number(local.getUTCFullYear()+String(local.getUTCMonth()+1).padStart(2,"0")+String(local.getUTCDate()).padStart(2,"0"));
  const heven=Number(String(local.getUTCHours()).padStart(2,"0")+String(local.getUTCMinutes()).padStart(2,"0")+String(local.getUTCSeconds()).padStart(2,"0"));
  const code="12345678901234567",originalFetch=globalThis.fetch,calls=new Map();
  globalThis.fetch=async url=>{
    const value=String(url),count=(calls.get(value)||0)+1;calls.set(value,count);
    if(value.includes("Instrument/GetInstrumentSearch"))
      return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عیار",insCode:code}]}),{status:200});
    if(value.includes("ClosingPrice/GetClosingPriceInfo"))
      return new Response(JSON.stringify({closingPriceInfo:{insCode:code,dEven:deven,hEven:heven,pDrCotVal:105000,pClosing:104500,instrumentState:{cEtaval:"A"}}}),{status:200});
    if(value.includes("BestLimits"))
      return new Response(JSON.stringify({bestLimits:[{pd:104900,qd:500,po:105100,qo:600}]}),{status:200});
    if(value.includes("Fund/GetETFByInsCode")||value.includes("Trade/GetTrade"))
      return new Response("temporarily unavailable",{status:503});
    throw new Error("Unexpected TSETMC URL "+value);
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/snapshot"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.status,"PARTIAL",JSON.stringify(body));
    assert.equal(body.market_data_role,"DISPLAY_ONLY");
    assert.equal(body.price,105000);
    assert.equal(body.best_bid.price,104900);
    assert.equal(body.best_ask.price,105100);
    assert.equal(body.redemption_nav,null);
    assert.equal(body.premium_discount_pct,null);
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.deepEqual(body.failed_endpoints,["Fund","Trade"]);
    assert.equal([...calls.entries()].filter(([url])=>url.includes("Fund/GetETFByInsCode")).at(0)[1],2);
  } finally {globalThis.fetch=originalFetch;}
});

test("Ayar relay verifies GitHub Actions OIDC identity before storing a display-only snapshot",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-relay-oidc-storage-test")).default;
  const store=new Map();
  const kv={
    async put(key,value,options){store.set(key,{value,options});},
    async get(key){return store.get(key)?.value??null;}
  };
  const now=Date.now(),nowSec=Math.floor(now/1000);
  const pair=await crypto.subtle.generateKey({
    name:"RSASSA-PKCS1-v1_5",modulusLength:2048,
    publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"
  },true,["sign","verify"]);
  const jwk=await crypto.subtle.exportKey("jwk",pair.publicKey);
  jwk.kid="test-oidc-key";jwk.alg="RS256";jwk.use="sig";
  const encode=value=>btoa(String.fromCharCode(...new TextEncoder().encode(
    typeof value==="string"?value:JSON.stringify(value))))
    .replace(/=/g,"").replace(/\+/g,"-").replace(/\//g,"_");
  const header=encode({alg:"RS256",typ:"JWT",kid:jwk.kid});
  const claims=encode({
    iss:"https://token.actions.githubusercontent.com",
    aud:"api://ayyar-smart-trader-ayar-relay",
    exp:nowSec+300,iat:nowSec,nbf:nowSec-5,
    repository:"shhbitkif-ship-it/ayyar-smart-trader",
    ref:"refs/heads/main",
    workflow_ref:"shhbitkif-ship-it/ayyar-smart-trader/.github/workflows/ayar-relay.yml@refs/heads/main",
    job_workflow_ref:"shhbitkif-ship-it/ayyar-smart-trader/.github/workflows/ayar-relay.yml@refs/heads/main",
    event_name:"push"
  });
  const signingInput=header+"."+claims;
  const signature=await crypto.subtle.sign("RSASSA-PKCS1-v1_5",pair.privateKey,
    new TextEncoder().encode(signingInput));
  const signaturePart=btoa(String.fromCharCode(...new Uint8Array(signature)))
    .replace(/=/g,"").replace(/\+/g,"-").replace(/\//g,"_");
  const token=signingInput+"."+signaturePart;
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    assert.equal(String(url),"https://token.actions.githubusercontent.com/.well-known/jwks");
    return new Response(JSON.stringify({keys:[jwk]}),{
      status:200,headers:{"content-type":"application/json"}
    });
  };
  const payload={
    source:"TSETMC",symbol:"AYAR",ins_code:"1234567890",
    price:125000,closing_price:124500,redemption_nav:124000,subscription_nav:124200,
    quote_at:new Date(now-30000).toISOString(),nav_at:new Date(now-35000).toISOString(),
    retrieved_at:new Date(now).toISOString(),
    best_bid:{price:124900,volume:5000},best_ask:{price:125100,volume:4500},
    order_book_levels:5,trade_tape_sample_count:0
  };
  try{
    const url="https://unit.test/v1/internal/market/ayar-relay";
    const unauthorized=await isolatedWorker.fetch(new Request(url,{method:"POST",
      headers:{"content-type":"application/json"},body:JSON.stringify(payload)}),{SIGNAL_HISTORY:kv});
    assert.equal(unauthorized.status,401);
    const accepted=await isolatedWorker.fetch(new Request(url,{method:"POST",
      headers:{"content-type":"application/json",authorization:"Bearer "+token},
      body:JSON.stringify(payload)}),{SIGNAL_HISTORY:kv});
    assert.equal(accepted.status,200);
    const acceptedBody=await accepted.json();
    assert.equal(acceptedBody.status,"ACCEPTED");
    assert.equal(acceptedBody.market_data_role,"DISPLAY_ONLY");
    assert.equal(acceptedBody.signal_eligible,false);
    assert.equal(acceptedBody.execution_enabled,false);
    assert.equal(store.get("market:ayar:github-relay:v1").options.expirationTtl,900);
    const served=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/relayed-snapshot"),{SIGNAL_HISTORY:kv});
    assert.equal(served.status,200);
    const body=await served.json();
    assert.equal(body.status,"PARTIAL");
    assert.equal(body.price,125000);
    assert.equal(body.market_data_role,"DISPLAY_ONLY");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    const stalePayload={...payload,quote_at:new Date(now-1800000).toISOString(),
      nav_at:new Date(now-1800000).toISOString()};
    const rejected=await isolatedWorker.fetch(new Request(url,{method:"POST",
      headers:{"content-type":"application/json",authorization:"Bearer "+token},
      body:JSON.stringify(stalePayload)}),{SIGNAL_HISTORY:kv});
    assert.equal(rejected.status,422);
  }finally{globalThis.fetch=originalFetch;}
});

test("standard Ayar snapshot endpoint prefers a fresh GitHub relay and stays display-only",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-snapshot-relay-preference-test")).default;
  const now=Date.now(),store=new Map();
  store.set("market:ayar:github-relay:v1",JSON.stringify({
    status:"LIVE",symbol:"AYAR",source:"TSETMC_GITHUB_ACTIONS_RELAY",ins_code:"1234567890",
    price:125000,closing_price:124500,redemption_nav:124000,subscription_nav:124200,
    quote_at:new Date(now-30000).toISOString(),nav_at:new Date(now-35000).toISOString(),
    retrieved_at:new Date(now-10000).toISOString(),best_bid:{price:124900,volume:5000},
    best_ask:{price:125100,volume:4500},order_book_levels:5,trade_tape_sample_count:12
  }));
  const env={SIGNAL_HISTORY:{async get(key){return store.get(key)??null;}}};
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>{throw new Error("Direct TSETMC access must not be used when relay is fresh");};
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/snapshot"),env);
    assert.equal(response.status,200);
    const body=await response.json();
    assert.equal(body.status,"PARTIAL");
    assert.equal(body.price,125000);
    assert.equal(body.source,"TSETMC_GITHUB_ACTIONS_RELAY");
    assert.equal(body.market_data_role,"DISPLAY_ONLY");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    const stale={...JSON.parse(store.get("market:ayar:github-relay:v1")),
      quote_at:new Date(now-1300000).toISOString(),
      nav_at:new Date(now-1300000).toISOString(),
      retrieved_at:new Date(now-10000).toISOString()};
    store.set("market:ayar:github-relay:v1",JSON.stringify(stale));
    const staleRelay=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/relayed-snapshot"),env);
    assert.equal(staleRelay.status,503);
    const staleBody=await staleRelay.json();
    assert.equal(staleBody.status,"STALE");
    assert.ok(staleBody.quote_age_seconds>1200);
    assert.equal(staleBody.signal_eligible,false);
  }finally{globalThis.fetch=originalFetch;}
});

test("market quotes feed exposes fresh Ayar relay as DISPLAY_ONLY and hides stale price",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-quotes-feed-relay-test")).default;
  const now=Date.now(),store=new Map();
  const relay={
    status:"LIVE",symbol:"AYAR",source:"TSETMC_GITHUB_ACTIONS_RELAY",ins_code:"1234567890",
    price:125000,closing_price:124500,redemption_nav:124000,subscription_nav:124200,
    quote_at:new Date(now-30000).toISOString(),nav_at:new Date(now-35000).toISOString(),
    retrieved_at:new Date(now-10000).toISOString(),best_bid:{price:124900,volume:5000},
    best_ask:{price:125100,volume:4500},order_book_levels:5,trade_tape_sample_count:0
  };
  store.set("market:ayar:github-relay:v1",JSON.stringify(relay));
  const env={SIGNAL_HISTORY:{async get(key){return store.get(key)??null;}}};
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    if(String(url)==="https://nerkhara.com/api/v1/latest.json")
      return new Response(JSON.stringify({items:[],generated_utc:new Date().toISOString()}),{
        status:200,headers:{"content-type":"application/json"}});
    if(String(url)==="https://xaus.com/api/v1/spot?compact=1") return new Response("{}",{status:503});
    throw new Error("Unexpected upstream URL "+String(url));
  };
  try{
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"),env);
    assert.equal(response.status,200);
    const body=await response.json();
    const quote=body.quotes.find(item=>item.symbol==="AYAR");
    assert.ok(quote);
    assert.equal(quote.price,125000);
    assert.equal(quote.status,"DISPLAY_ONLY");
    assert.equal(quote.unit,"ریال");
    assert.equal(body.ayar_relay.signal_eligible,false);
    assert.equal(body.ayar_relay.execution_enabled,false);
    store.set("market:ayar:github-relay:v1",JSON.stringify({
      ...relay,quote_at:new Date(now-1300000).toISOString(),
      nav_at:new Date(now-1300000).toISOString(),retrieved_at:new Date(now-10000).toISOString()
    }));
    const staleResponse=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"),env);
    const staleBody=await staleResponse.json();
    const staleQuote=staleBody.quotes.find(item=>item.symbol==="AYAR");
    assert.equal(staleQuote.status,"STALE");
    assert.equal(staleQuote.price,null);
  }finally{globalThis.fetch=originalFetch;}
});

test("Ayar snapshot keeps a fresh last quote display-only when order book is unavailable",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-quote-only-partial-test")).default;
  const now=Date.now(),local=new Date(now+210*60*1000);
  const deven=Number(local.getUTCFullYear()+String(local.getUTCMonth()+1).padStart(2,"0")+String(local.getUTCDate()).padStart(2,"0"));
  const heven=Number(String(local.getUTCHours()).padStart(2,"0")+String(local.getUTCMinutes()).padStart(2,"0")+String(local.getUTCSeconds()).padStart(2,"0"));
  const code="12345678901234567",originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("Instrument/GetInstrumentSearch"))
      return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عیار",insCode:code}]}),{status:200});
    if(value.includes("ClosingPrice/GetClosingPriceInfo"))
      return new Response(JSON.stringify({closingPriceInfo:{insCode:code,dEven:deven,hEven:heven,pDrCotVal:105000,pClosing:104500,instrumentState:{cEtaval:"A"}}}),{status:200});
    if(value.includes("BestLimits")||value.includes("Fund/GetETFByInsCode")||value.includes("Trade/GetTrade"))
      return new Response("temporarily unavailable",{status:503});
    throw new Error("Unexpected TSETMC URL "+value);
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/snapshot"));
    const body=await response.json();
    assert.equal(response.status,200,JSON.stringify(body));
    assert.equal(body.status,"PARTIAL",JSON.stringify(body));
    assert.equal(body.market_data_role,"DISPLAY_ONLY");
    assert.equal(body.price,105000);
    assert.equal(body.order_book_status,"UNAVAILABLE");
    assert.equal(body.best_bid,null);
    assert.equal(body.best_ask,null);
    assert.equal(body.order_book_spread_bps,null);
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.deepEqual(body.failed_endpoints,["BestLimits","Fund","Trade"]);
  } finally {globalThis.fetch=originalFetch;}
});

test("Ayar market snapshot blocks stale NAV even when the quote is fresh",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-stale-nav-block-test")).default;
  const now=Date.now(),local=new Date(now+210*60*1000),stale=new Date(now-3600*1000+210*60*1000);
  const dateParts=d=>({
    deven:Number(d.getUTCFullYear()+String(d.getUTCMonth()+1).padStart(2,"0")+String(d.getUTCDate()).padStart(2,"0")),
    hEven:Number(String(d.getUTCHours()).padStart(2,"0")+String(d.getUTCMinutes()).padStart(2,"0")+String(d.getUTCSeconds()).padStart(2,"0"))
  });
  const q=dateParts(local),n=dateParts(stale),code="12345678901234567",originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("Instrument/GetInstrumentSearch"))
      return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عیار",insCode:code}]}),{status:200});
    if(value.includes("ClosingPrice/GetClosingPriceInfo"))
      return new Response(JSON.stringify({closingPriceInfo:{insCode:code,...q,pDrCotVal:105000,pClosing:104500,instrumentState:{cEtaval:"A"}}}),{status:200});
    if(value.includes("Fund/GetETFByInsCode"))
      return new Response(JSON.stringify({etf:{insCode:code,...n,pRedTran:100000,pSubTran:100500}}),{status:200});
    if(value.includes("BestLimits"))
      return new Response(JSON.stringify({bestLimits:[{pd:104900,qd:500,po:105100,qo:600}]}),{status:200});
    if(value.includes("Trade/GetTrade"))
      return new Response(JSON.stringify({trade:[]}),{status:200});
    throw new Error("Unexpected TSETMC URL "+value);
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/snapshot"));
    const body=await response.json();
    assert.equal(body.status,"UNAVAILABLE");
    assert.match(body.reason,/stale or misaligned/i);
    assert.equal(body.price,undefined);
    assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;}
});


test("Ayar quality endpoint blocks readiness when thresholds are not configured",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-quality-unconfigured-test")).default;
  const now=Date.now(),local=new Date(now+210*60*1000);
  const deven=Number(local.getUTCFullYear()+String(local.getUTCMonth()+1).padStart(2,"0")+String(local.getUTCDate()).padStart(2,"0"));
  const heven=Number(String(local.getUTCHours()).padStart(2,"0")+String(local.getUTCMinutes()).padStart(2,"0")+String(local.getUTCSeconds()).padStart(2,"0"));
  const code="12345678901234567",originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("Instrument/GetInstrumentSearch")) return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عیار",insCode:code}]}),{status:200});
    if(value.includes("ClosingPrice/GetClosingPriceInfo")) return new Response(JSON.stringify({closingPriceInfo:{insCode:code,dEven:deven,hEven:heven,pDrCotVal:105000,pClosing:104500,instrumentState:{cEtaval:"A"}}}),{status:200});
    if(value.includes("Fund/GetETFByInsCode")) return new Response(JSON.stringify({etf:{insCode:code,deven,hEven:heven,pRedTran:100000,pSubTran:100500}}),{status:200});
    if(value.includes("BestLimits")) return new Response(JSON.stringify({bestLimits:[{pd:104900,qd:500,po:105100,qo:600}]}),{status:200});
    if(value.includes("Trade/GetTrade")) return new Response(JSON.stringify({trade:[{pTran:105000,qTitTran:10}]}),{status:200});
    throw new Error("Unexpected TSETMC URL "+value);
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/quality"));
    const body=await response.json();
    assert.equal(body.status,"DIAGNOSTIC_ONLY");
    assert.equal(body.liquidity_status,"UNCONFIGURED");
    assert.equal(body.trade_readiness,"BLOCKED");
    assert.equal(body.premium_state,"PREMIUM");
    assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;}
});

test("Ayar quality endpoint evaluates explicit liquidity limits without issuing a trade signal",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-quality-configured-test")).default;
  const now=Date.now(),local=new Date(now+210*60*1000);
  const deven=Number(local.getUTCFullYear()+String(local.getUTCMonth()+1).padStart(2,"0")+String(local.getUTCDate()).padStart(2,"0"));
  const heven=Number(String(local.getUTCHours()).padStart(2,"0")+String(local.getUTCMinutes()).padStart(2,"0")+String(local.getUTCSeconds()).padStart(2,"0"));
  const code="12345678901234567",originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("Instrument/GetInstrumentSearch")) return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عیار",insCode:code}]}),{status:200});
    if(value.includes("ClosingPrice/GetClosingPriceInfo")) return new Response(JSON.stringify({closingPriceInfo:{insCode:code,dEven:deven,hEven:heven,pDrCotVal:105000,pClosing:104500,qTotCap:9000000000,qTotTran5J:90000,instrumentState:{cEtaval:"A"}}}),{status:200});
    if(value.includes("Fund/GetETFByInsCode")) return new Response(JSON.stringify({etf:{insCode:code,deven,hEven:heven,pRedTran:100000,pSubTran:100500}}),{status:200});
    if(value.includes("BestLimits")) return new Response(JSON.stringify({bestLimits:[{pd:104900,qd:500,po:105100,qo:600}]}),{status:200});
    if(value.includes("Trade/GetTrade")) return new Response(JSON.stringify({trade:[{pTran:105000,qTitTran:10}]}),{status:200});
    throw new Error("Unexpected TSETMC URL "+value);
  };
  try {
    const env={AYAR_MAX_SPREAD_BPS:"25",AYAR_MIN_DAILY_TRADED_VALUE_RIAL:"1000000",
      AYAR_MIN_BID_DEPTH_RIAL:"1000000",AYAR_MIN_ASK_DEPTH_RIAL:"1000000"};
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/quality"),env);
    const body=await response.json();
    assert.equal(body.status,"EVALUATED");
    assert.equal(body.liquidity_status,"FAIL");
    assert.equal(body.trade_readiness,"BLOCKED");
    assert.equal(body.premium_state,"PREMIUM");
    assert.equal(body.execution_enabled,false);
    assert.deepEqual(body.failed_checks,["daily_traded_value_ok"]);
    assert.ok(body.reasons.includes("PROVIDER_TURNOVER_FIELD_SEMANTICS_UNVERIFIED"));
    assert.equal(body.measures.daily_traded_value_rial,null);
    assert.equal(body.measures.trade_tape_sample_value_rial,1050000);
    assert.equal(body.measures.trade_tape_value_role,"SAMPLE_ONLY_NOT_DAILY_TURNOVER");
    assert.equal(body.measures.unverified_qTotCap,9000000000);
    assert.equal(body.measures.qTotCap_role,"UNVERIFIED_NOT_USED_AS_DAILY_TURNOVER");
  } finally {globalThis.fetch=originalFetch;}
});


test("Ayar market snapshot rejects overflowing derived order-book metrics",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-overflowing-depth-test")).default;
  const now=Date.now(),local=new Date(now+210*60*1000);
  const deven=Number(local.getUTCFullYear()+String(local.getUTCMonth()+1).padStart(2,"0")+String(local.getUTCDate()).padStart(2,"0"));
  const heven=Number(String(local.getUTCHours()).padStart(2,"0")+String(local.getUTCMinutes()).padStart(2,"0")+String(local.getUTCSeconds()).padStart(2,"0"));
  const code="12345678901234567",originalFetch=globalThis.fetch;
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("Instrument/GetInstrumentSearch")) return new Response(JSON.stringify({instrumentSearch:[{lVal18AFC:"عیار",insCode:code}]}),{status:200});
    if(value.includes("ClosingPrice/GetClosingPriceInfo")) return new Response(JSON.stringify({closingPriceInfo:{insCode:code,dEven:deven,hEven:heven,pDrCotVal:105000,pClosing:104500,instrumentState:{cEtaval:"A"}}}),{status:200});
    if(value.includes("Fund/GetETFByInsCode")) return new Response(JSON.stringify({etf:{insCode:code,deven,hEven:heven,pRedTran:100000,pSubTran:100500}}),{status:200});
    if(value.includes("BestLimits")) return new Response(JSON.stringify({bestLimits:[{pd:100000,qd:1e308,po:100100,qo:1e308}]}),{status:200});
    if(value.includes("Trade/GetTrade")) return new Response(JSON.stringify({trade:[]}),{status:200});
    throw new Error("Unexpected TSETMC URL "+value);
  };
  try {
    const response=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/ayar/snapshot"));
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"UNAVAILABLE");
    assert.match(body.reason,/outside safe numeric bounds/i);
    assert.equal(body.price,undefined);
    assert.equal(body.execution_enabled,false);
  } finally {globalThis.fetch=originalFetch;}
});


test("SiftingIO consensus diagnostic preserves actionable details when its probe is unconfirmed",async()=>{
  const isolatedWorker=(await import("./worker_core.js?siftingio-unconfirmed-details-test")).default;
  const originalFetch=globalThis.fetch,originalNow=Date.now;
  const now=Date.parse("2026-11-25T18:00:30Z");
  Date.now=()=>now;
  const intervalMs=900000,lastClosed=Math.floor(now/intervalMs)*intervalMs-intervalMs;
  const rows=Array.from({length:70},(_,i)=>{
    const adjusted=i>=35?i+2:i;
    const t=lastClosed-(69-adjusted)*intervalMs,open=4000+i*.1,close=open+.05;
    return {t,o:open,h:close+.1,l:open-.1,c:close,v:10};
  });
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("/v1/last/quote/commodities/XAUUSD"))
      return new Response(JSON.stringify({s:"XAUUSD",b:4000.1,a:4000.3,t:now-2000}),{status:200});
    if(value.includes("/v1/hist/commodities/XAUUSD/bars"))
      return new Response(JSON.stringify({data:rows,meta:{symbol:"XAUUSD",interval:"15m",as_of:new Date(now-1000).toISOString()}}),{status:200});
    throw new Error("Unexpected provider URL "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/siftingio-consensus-diagnostic",{headers:{
        authorization:"Bearer "+"x".repeat(40)
      }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40),SIFTING_API_KEY:"sifting_test_key"});
    const body=await response.json();
    assert.equal(response.status,200);
    assert.equal(body.status,"UNCONFIRMED");
    assert.equal(body.reason,"SIFTINGIO_BARS_NOT_READY");
    assert.equal(body.siftingio.bars.status,"UNCONFIRMED");
    assert.ok(body.siftingio.bars.gap_count>0);
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});

test("SiftingIO cross-provider diagnostic compares aligned OHLC with XAUS and BIQUOTE without authorizing signals",async()=>{
  const isolatedWorker=(await import("./worker_core.js?siftingio-cross-provider-test")).default;
  const originalFetch=globalThis.fetch,originalNow=Date.now;
  const now=Date.parse("2026-11-25T18:00:30Z");
  Date.now=()=>now;
  const intervalMs=900000,lastClosed=Math.floor(now/intervalMs)*intervalMs-intervalMs;
  const rows=Array.from({length:80},(_,i)=>{
    const t=lastClosed-(79-i)*intervalMs,open=4000+i*.1,close=open+.05;
    return {t,o:open,h:close+.1,l:open-.1,c:close,v:10};
  });
  globalThis.fetch=async(url)=>{
    const value=String(url);
    if(value.includes("/v1/last/quote/commodities/XAUUSD"))
      return new Response(JSON.stringify({s:"XAUUSD",b:4000.1,a:4000.3,t:now-2000}),{status:200});
    if(value.includes("/v1/hist/commodities/XAUUSD/bars"))
      return new Response(JSON.stringify({data:rows,meta:{symbol:"XAUUSD",interval:"15m",as_of:new Date(now-1000).toISOString()}}),{status:200});
    if(value.includes("xaus.com/api/v1/chart"))
      return new Response(JSON.stringify({data_state:{status:"fresh",as_of:new Date(now-1000).toISOString(),age_seconds:1},
        points:rows.map(r=>({t:r.t,o:r.o,h:r.h,l:r.l,c:r.c}))}),{status:200});
    if(value.includes("biquote.io/api/XAUUSD/ohlc"))
      return new Response(JSON.stringify({symbol:"XAUUSD",interval:"15m",bars:rows.map(r=>({
        openTime:new Date(r.t).toISOString(),isOpen:false,open:r.o,high:r.h,low:r.l,close:r.c
      }))}),{status:200});
    throw new Error("Unexpected provider URL "+value);
  };
  try{
    const response=await isolatedWorker.fetch(new Request(
      "https://unit.test/v1/internal/market/siftingio-consensus-diagnostic",{headers:{
        authorization:"Bearer "+"x".repeat(40)
      }}),{BACKEND_CANDLES_TOKEN:"x".repeat(40),SIFTING_API_KEY:"sifting_test_key"});
    assert.equal(response.status,200);
    const body=await response.json();
    assert.equal(body.status,"COMPARISON_PASSED",JSON.stringify(body));
    assert.deepEqual(body.comparisons.map(item=>item.provider),["XAUS","BIQUOTE"]);
    assert.ok(body.comparisons.every(item=>item.overlap_candles>=3));
    assert.ok(body.comparisons.every(item=>item.max_ohlc_spread_pct===0));
    assert.equal(body.independence_status,"UNVERIFIED");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;Date.now=originalNow;}
});


test("scheduled SiftingIO diagnostic runs at most once per UTC hour and exposes only stored read-only status",async()=>{
  const store=new Map();
  const kv={
    async put(key,value,options){store.set(key,{value:JSON.parse(value),options});},
    async get(key){return store.get(key)?.value??null;}
  };
  const env={SIGNAL_HISTORY:kv,
    PAPER_ACCOUNTS:{getByName(){return {async listAccountIds(){return [];}}}}};
  const originalFetch=globalThis.fetch;
  let providerCalls=0;
  globalThis.fetch=async()=>{providerCalls++;throw new Error("No provider request is expected without SIFTING_API_KEY");};
  try{
    const firstAt=Date.parse("2026-12-01T10:02:00Z");
    const first=await worker.scheduled({cron:"2 * * * *",scheduledTime:firstAt},env);
    assert.equal(first.status,"DIAGNOSTIC_ONLY");
    assert.equal(first.market_diagnostic.status,"NOT_CONFIGURED");
    assert.equal(first.market_diagnostic.signal_eligible,false);
    assert.equal(first.market_diagnostic.execution_enabled,false);
    assert.equal(providerCalls,0);
    const latest=await worker.fetch(new Request("https://unit.test/v1/market/diagnostics/siftingio"),env);
    assert.equal(latest.status,200);
    const latestBody=await latest.json();
    assert.equal(latestBody.status,"NOT_CONFIGURED");
    assert.equal(latestBody.cadence,"HOURLY");
    assert.equal(latestBody.signal_eligible,false);
    assert.equal(latestBody.execution_enabled,false);
    const second=await worker.scheduled({cron:"2 * * * *",scheduledTime:firstAt+5*60*1000},env);
    assert.equal(second.market_diagnostic.status,"SKIPPED_THROTTLED");
    assert.equal(providerCalls,0);
    const hourlyKey="market-diagnostic:siftingio:hour:"+Math.floor(firstAt/3600000);
    const hourly=store.get(hourlyKey);
    assert.equal(hourly.value.status,"NOT_CONFIGURED");
    assert.equal(hourly.value.started_at,new Date(firstAt).toISOString());
    assert.equal(hourly.value.signal_eligible,false);
    assert.equal(hourly.value.execution_enabled,false);
    assert.equal(hourly.options.expirationTtl,48*60*60);
    assert.equal([...store.keys()].filter(key=>key.startsWith("market-diagnostic:siftingio:hour:")).length,1);
  }finally{globalThis.fetch=originalFetch;}
});

test("SiftingIO scheduled diagnostic failure is isolated from paper monitor and never authorizes signals",async()=>{
  const store=new Map();
  const kv={
    async put(key,value,options){store.set(key,{value:JSON.parse(value),options});},
    async get(key){return store.get(key)?.value??null;}
  };
  const env={SIGNAL_HISTORY:kv,
    PAPER_ACCOUNTS:{getByName(){return {async listAccountIds(){return [];}}}},
    SIFTING_API_KEY:"test-only-key"};
  const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>{throw new Error("simulated upstream outage");};
  try{
    const result=await worker.scheduled({cron:"2 * * * *",
      scheduledTime:Date.parse("2026-12-01T11:02:00Z")},env);
    assert.equal(result.status,"DIAGNOSTIC_ONLY");
    assert.equal(result.market_diagnostic.status,"UNAVAILABLE");
    assert.equal(result.market_diagnostic.signal_eligible,false);
    assert.equal(result.market_diagnostic.execution_enabled,false);
    const latest=await worker.fetch(new Request("https://unit.test/v1/market/diagnostics/siftingio"),env);
    const body=await latest.json();
    assert.equal(latest.status,200);
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(JSON.stringify(body).includes("test-only-key"),false);
    const hourlyKey="market-diagnostic:siftingio:hour:"+Math.floor(Date.parse("2026-12-01T11:02:00Z")/3600000);
    const hourly=store.get(hourlyKey);
    assert.equal(hourly.value.status,"UNAVAILABLE");
    assert.equal(hourly.value.reason,"simulated upstream outage");
    assert.equal(hourly.value.signal_eligible,false);
    assert.equal(hourly.value.execution_enabled,false);
  }finally{globalThis.fetch=originalFetch;}
});

test("SiftingIO latest diagnostic endpoint fails closed when no scheduled result exists",async()=>{
  const response=await worker.fetch(new Request("https://unit.test/v1/market/diagnostics/siftingio"),{
    SIGNAL_HISTORY:{async get(){return null;}}
  });
  assert.equal(response.status,404);
  const body=await response.json();
  assert.equal(body.status,"NOT_RUN");
  assert.equal(body.signal_eligible,false);
  assert.equal(body.execution_enabled,false);
});


test("five-minute paper-monitor cron does not run the hourly SiftingIO diagnostic",async()=>{
  const store=new Map();
  const env={SIGNAL_HISTORY:{
    async put(key,value){store.set(key,JSON.parse(value));},
    async get(key){return store.get(key)??null;}
  },PAPER_ACCOUNTS:{getByName(){return {async listAccountIds(){return [];}}}}};
  const result=await worker.scheduled({cron:"*/5 * * * *",
    scheduledTime:Date.parse("2026-12-01T12:05:00Z")},env);
  assert.equal(result.status,"IDLE");
  assert.equal(result.market_diagnostic,undefined);
  assert.equal([...store.keys()].some(key=>key.startsWith("market-diagnostic:siftingio:")),false);
});


test("cached near-expiry NerkhAra and XAUS quotes are invalidated before their cache TTL ends",async()=>{
  const isolatedWorker=(await import("./worker_core.js?cached-quote-freshness-boundary")).default;
  const originalFetch=globalThis.fetch;
  const originalNow=Date.now;
  const base=originalNow();
  Date.now=()=>base;
  const nearExpiryItems=freshItems.map(row=>({...row,updated_utc:new Date(base-659_000).toISOString()}));
  globalThis.fetch=async url=>{
    const value=String(url);
    if(value.includes("nerkhara.com")) return new Response(JSON.stringify({
      generated_utc:new Date(base).toISOString(),items:nearExpiryItems
    }),{status:200,headers:{"content-type":"application/json"}});
    if(value.includes("xaus.com/api/v1/spot")) {
      const stamp=new Date(base-119_000).toISOString();
      return new Response(JSON.stringify(xausSpotFixture(stamp)),{
        status:200,headers:{"content-type":"application/json"}});
    }
    throw new Error("Unexpected provider URL: "+value);
  };
  try{
    const first=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const firstBody=await first.json();
    assert.equal(firstBody.quotes.find(q=>q.symbol==="GOLD18").status,"REFERENCE");
    assert.equal(firstBody.quotes.find(q=>q.symbol==="XAUUSD").status,"LIVE");
    Date.now=()=>base+5_000;
    const second=await isolatedWorker.fetch(new Request("https://unit.test/v1/market/quotes"));
    const secondBody=await second.json();
    for(const symbol of ["GOLD18","XAUUSD"]){
      const quote=secondBody.quotes.find(q=>q.symbol===symbol);
      assert.equal(quote.status,"STALE",symbol+" must expire inside the cached snapshot");
      assert.equal(quote.price,null,symbol+" stale cached price must be hidden");
    }
    assert.equal(secondBody.live_quotes,0);
    assert.equal(secondBody.reference_quotes,0);
    assert.equal(secondBody.status,"UNAVAILABLE");
  }finally{
    globalThis.fetch=originalFetch;
    Date.now=originalNow;
  }
});


test("AYAR discovery timeout fails closed with explicit display-only safety metadata",async()=>{
  const isolatedWorker=(await import("./worker_core.js?ayar-discovery-timeout-safety-test")).default;
  const originalFetch=globalThis.fetch;
  let calls=0;
  globalThis.fetch=async url=>{
    calls++;
    assert.ok(String(url).includes("https://cdn.tsetmc.com/api/Instrument/GetInstrumentSearch/"));
    const error=new Error("upstream operation timed out");
    error.name="TimeoutError";
    throw error;
  };
  try{
    const response=await isolatedWorker.fetch(
      new Request("https://unit.test/v1/market/ayar/discovery"));
    assert.equal(response.status,200);
    const body=await response.json();
    assert.equal(calls,2);
    assert.equal(body.status,"UNAVAILABLE");
    assert.equal(body.symbol,"AYAR");
    assert.equal(body.failure_class,"UPSTREAM_TIMEOUT_OR_NETWORK_ROUTE_BLOCKED");
    assert.equal(body.market_status,"UNAVAILABLE");
    assert.equal(body.market_data_role,"DISPLAY_ONLY");
    assert.equal(body.signal_eligible,false);
    assert.equal(body.execution_enabled,false);
    assert.equal(body.ins_code,undefined);
    assert.equal(body.price,undefined);
  }finally{globalThis.fetch=originalFetch;}
});


test("AYAR device registration is proxied only to the configured HTTPS backend origin",async()=>{
  const originalFetch=globalThis.fetch;
  let captured;
  globalThis.fetch=async(url,init)=>{
    captured={url:String(url),init};
    return new Response(JSON.stringify({device_id:"123e4567-e89b-42d3-a456-426614174000",
      status:"REGISTERED",signal_eligible:false,execution_enabled:false}),
      {status:201,headers:{"content-type":"application/json","set-cookie":"must-not-forward"}});
  };
  try{
    const payload={pairing_token:"one-time-token",public_key:"public-key-base64"};
    const response=await worker.fetch(new Request("https://unit.test/v1/relay/devices/register",{
      method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(payload)
    }),{AYAR_BACKEND_ORIGIN:"https://api.example.test"});
    const body=await response.json();
    assert.equal(response.status,201);
    assert.equal(body.status,"REGISTERED");
    assert.equal(captured.url,"https://api.example.test/v1/relay/devices/register");
    assert.equal(captured.init.method,"POST");
    assert.equal(captured.init.redirect,"manual");
    assert.deepEqual(JSON.parse(new TextDecoder().decode(captured.init.body)),payload);
    assert.deepEqual(Object.keys(captured.init.headers).sort(),["accept","content-type"]);
    assert.equal(response.headers.get("set-cookie"),null);
    assert.equal(response.headers.get("cache-control"),"no-store");
  }finally{globalThis.fetch=originalFetch;}
});

test("AYAR device observation proxy accepts only UUID path and forwards exact signed bytes",async()=>{
  const originalFetch=globalThis.fetch;
  let captured;
  globalThis.fetch=async(url,init)=>{
    captured={url:String(url),init};
    return new Response(JSON.stringify({accepted:true,signal_eligible:false,execution_enabled:false}),
      {status:202,headers:{"content-type":"application/json"}});
  };
  try{
    const deviceId="123e4567-e89b-42d3-a456-426614174000";
    const raw=JSON.stringify({device_id:deviceId,signature:"detached-signature",payload:{price:123}});
    const response=await worker.fetch(new Request(
      "https://unit.test/v1/relay/devices/"+deviceId+"/observations",{
        method:"POST",headers:{"content-type":"application/json"},body:raw
      }),{AYAR_BACKEND_ORIGIN:"https://api.example.test/"});
    const body=await response.json();
    assert.equal(response.status,202);
    assert.equal(body.accepted,true);
    assert.equal(captured.url,"https://api.example.test/v1/relay/devices/"+deviceId+"/observations");
    assert.equal(new TextDecoder().decode(captured.init.body),raw);
  }finally{globalThis.fetch=originalFetch;}
});

test("AYAR relay proxy fails closed on unconfigured or non-HTTPS backend origins",async()=>{
  const originalFetch=globalThis.fetch;
  let calls=0;
  globalThis.fetch=async()=>{calls++;return new Response("unexpected",{status:200});};
  try{
    const request=()=>new Request("https://unit.test/v1/relay/devices/register",{
      method:"POST",headers:{"content-type":"application/json"},body:"{}"
    });
    const missing=await worker.fetch(request(),{});
    assert.equal(missing.status,503);
    const insecure=await worker.fetch(request(),{AYAR_BACKEND_ORIGIN:"http://api.example.test"});
    assert.equal(insecure.status,503);
    const path=await worker.fetch(request(),{AYAR_BACKEND_ORIGIN:"https://api.example.test/untrusted"});
    assert.equal(path.status,503);
    assert.equal(calls,0);
  }finally{globalThis.fetch=originalFetch;}
});

test("AYAR relay proxy refuses redirects and does not expose arbitrary revoke routes",async()=>{
  const originalFetch=globalThis.fetch;
  let calls=0;
  globalThis.fetch=async()=>{calls++;return new Response(null,{status:307,headers:{location:"https://evil.example/"}});};
  try{
    const register=await worker.fetch(new Request("https://unit.test/v1/relay/devices/register",{
      method:"POST",headers:{"content-type":"application/json"},body:"{}"
    }),{AYAR_BACKEND_ORIGIN:"https://api.example.test"});
    assert.equal(register.status,502);
    const revoke=await worker.fetch(new Request(
      "https://unit.test/v1/relay/devices/123e4567-e89b-42d3-a456-426614174000/revoke",{
        method:"POST",headers:{"content-type":"application/json"},body:"{}"
      }),{AYAR_BACKEND_ORIGIN:"https://api.example.test"});
    assert.equal(revoke.status,404);
    assert.equal(calls,1);
  }finally{globalThis.fetch=originalFetch;}
});

test("AYAR relay proxy enforces route methods, query rejection and body limits",async()=>{
  const origin="https://unit.test/v1/relay/devices/register";
  const get=await worker.fetch(new Request(origin));
  assert.equal(get.status,405);
  const query=await worker.fetch(new Request(origin+"?next=https://evil.example",{
    method:"POST",headers:{"content-type":"application/json"},body:"{}"
  }),{AYAR_BACKEND_ORIGIN:"https://api.example.test"});
  assert.equal(query.status,400);
  const large=await worker.fetch(new Request(origin,{
    method:"POST",headers:{"content-type":"application/json"},body:"x".repeat(8193)
  }),{AYAR_BACKEND_ORIGIN:"https://api.example.test"});
  assert.equal(large.status,413);
});
