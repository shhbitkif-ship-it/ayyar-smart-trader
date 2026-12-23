import test from "node:test";
import assert from "node:assert/strict";
import { runAyarAgentCouncil } from "./ayar_signal_engine.js";

const history = (n=90) => ({series:Array.from({length:n},(_,i)=>({
  date:new Date(Date.UTC(2026,0,1+i)).toISOString().slice(0,10),
  price:100000+i*500
}))});
const market = (now=Date.now()) => ({symbol:"AYAR",ins_code:"12345678901234567",status:"LIVE",
  quote_at:new Date(now-30000).toISOString(),nav_at:new Date(now-30000).toISOString(),
  price:150000, premium_discount_pct:0.2,order_book_spread_bps:5,
  order_book_bid_depth_rial:100000000,order_book_ask_depth_rial:100000000,
  daily_traded_value_rial:500000000});

test("AYAR council exposes independent specialist agents and fail-closed signal",()=>{
 const now=Date.now(),result=runAyarAgentCouncil({market:market(now),history:history(),now});
 assert.equal(result.symbol,"AYAR");
 assert.deepEqual(Object.keys(result.agents).sort(),["coordinator","data_quality","liquidity","nav","risk","technical"]);
 assert.equal(result.agents.technical.status,"ANALYZED");
 assert.equal(result.execution_enabled,false);
 assert.equal(result.mode,"PAPER_ONLY");
 assert.equal(result.signal,"NO_TRADE"); // configuration gates are deliberately required
});

test("AYAR council blocks stale quotes and short history",()=>{
 const now=Date.now(),stale=market(now);stale.quote_at=new Date(now-300000).toISOString();
 const result=runAyarAgentCouncil({market:stale,history:history(30),now});
 assert.equal(result.signal,"NO_TRADE");
 assert.ok(result.agents.data_quality.reasons.includes("QUOTE_STALE_OR_INVALID"));
 assert.ok(result.agents.data_quality.reasons.includes("AT_LEAST_60_VALID_DAILY_CLOSINGS_REQUIRED"));
 assert.equal(result.signal_eligible,false);
});

test("AYAR council blocks unverified turnover even when book limits are configured",()=>{
 const now=Date.now(),m=market(now);delete m.daily_traded_value_rial;
 const result=runAyarAgentCouncil({market:m,history:history(),now,config:{
  max_spread_bps:20,min_bid_depth_rial:1000,min_ask_depth_rial:1000}});
 assert.ok(result.agents.liquidity.reasons.includes("VERIFIED_DAILY_TURNOVER_UNAVAILABLE"));
 assert.equal(result.signal,"NO_TRADE");
});
