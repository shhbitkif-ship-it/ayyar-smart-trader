package com.ayyar.smarttrader

import android.os.Bundle
import android.content.Context
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

data class AyarQuoteUi(val name:String,val price:String,val unit:String,val source:String,val status:String,val timestamp:String,val notice:String,val priceLabel:String = "قیمت آخرین معامله")
data class QuoteUi(val symbol:String,val name:String,val price:String,val unit:String,val source:String,val status:String,val timestamp:String)
data class HistoryPoint(val date:String,val value:Double)
data class HistoryUi(val symbol:String,val points:List<HistoryPoint>,val note:String)
data class IndicatorUi(val ema20:Double,val ema50:Double,val rsi14:Double,val macd:Double,val signal:Double,val histogram:Double)
data class SignalUi(val signal:String,val signalId:String,val confidence:Int,val trend:String,val entry:String,val stop:String,val target:String,val lastCandle:String,val status:String,val reason:String,val timeframes:String,val regime:String,val regimeReason:String,val qualityStatus:String,val qualityReasons:String,val qualityProgress:String)
data class BacktestUi(val interval:String,val candleCount:Int,val startingCapital:Double,val finalEquity:Double,val netReturnPct:Double,val maxDrawdownPct:Double,val longestUnderwater:Int,val underwaterSharePct:Double,val ulcerIndexPct:Double,val maxDrawdownRecovered:Boolean,val recoveryCandles:Int?,val recoveryAt:String,val longestLossStreak:Int,val currentLossStreak:Int,val worstLossRunPnl:Double,val averageLoss:Double,val closedTrades:Int,val winRatePct:Double,val profitFactor:String,val lastCandle:String,val warning:String)
data class AtrRiskBacktestUi(val interval:String,val candleCount:Int,val startingCapital:Double,val finalEquity:Double,val netReturnPct:Double,val maxDrawdownPct:Double,val closedTrades:Int,val winRatePct:Double,val profitFactor:String,val longestLossStreak:Int,val riskFraction:Double,val stopMultiple:Double,val rewardRisk:Double,val lastCandle:String,val warning:String)
data class StrategyComparisonUi(val interval:String,val candleCount:Int,val lastCandle:String,val startingCapital:Double,
 val emaEquity:Double,val emaReturn:Double,val emaDrawdown:Double,val emaTrades:Int,val emaWinRate:Double,val emaProfitFactor:String,
 val atrEquity:Double,val atrReturn:Double,val atrDrawdown:Double,val atrTrades:Int,val atrWinRate:Double,val atrProfitFactor:String,
 val returnDelta:Double,val drawdownDelta:Double,val warning:String)
data class OosComparisonUi(val interval:String,val candleCount:Int,val testStart:String,val testEnd:String,
 val emaReturn:Double,val emaDrawdown:Double,val emaTrades:Int,val emaSample:String,val emaRegimes:String,
 val atrReturn:Double,val atrDrawdown:Double,val atrTrades:Int,val atrSample:String,val atrRegimes:String,
 val warning:String)
data class SignalHistoryRow(val signal:String,val trend:String,val confidence:Int,val recordedAt:String,val lastCandle:String,val entry:String,val stop:String,val target:String)
data class CompareRow(val interval:String,val fast:Int,val slow:Int,val returnPct:Double,val drawdownPct:Double,val trades:Int,val winRate:Double,val status:String)
data class WalkForwardFold(val fold:Int,val strategy:String,val testStart:String,val testEnd:String,val returnPct:Double,val drawdownPct:Double,val trades:Int,val winRate:Double)
data class WalkForwardUi(val totalReturnPct:Double,val worstDrawdownPct:Double,val totalTrades:Int,val winRate:Double,val folds:List<WalkForwardFold>)
data class MarketDataHealthUi(val status:String,val quality:String,val provider:String,val interval:String,val candleCount:Int,val ageSeconds:Long,val gapCount:Int,val missingIntervals:Int,val largestGap:Int,val lastCandle:String,val note:String)
data class PaperMonitorStatusUi(val status:String,val provider:String,val interval:String,val accountsChecked:Int,val tradesProcessed:Int,val closedTrades:Int,val candleAt:String,val completedAt:String,val error:String,val mode:String)
data class SignalPerformanceHorizon(val horizon:Int,val scored:Int,val wins:Int,val losses:Int,val flats:Int,val winRate:Double?,val averageReturn:Double?,val averageFavorable:Double?,val averageAdverse:Double?)
data class SignalPerformancePeriodHorizon(val horizon:Int,val scored:Int,val averageNetReturn:Double?,val winRate:Double?,val sampleStatus:String)
data class SignalPerformancePeriod(val period:String,val horizons:List<SignalPerformancePeriodHorizon>)
data class SignalPerformanceRegime(val regime:String,val tradeable:Boolean,val horizons:List<SignalPerformancePeriodHorizon>)
data class SignalPerformanceConfidence(val band:String,val horizons:List<SignalPerformancePeriodHorizon>)
data class SignalPerformanceUi(val horizons:List<SignalPerformanceHorizon>,val periods:List<SignalPerformancePeriod>,val regimes:List<SignalPerformanceRegime>,val confidenceBands:List<SignalPerformanceConfidence>,val directionalSignals:Int,val pending:Int,val unavailable:Int,val lastCandle:String,val warning:String)
private val bg=Color(0xFF080B12); private val panel=Color(0xFF151C27); private val gold=Color(0xFFE2B965); private val muted=Color(0xFF929EAF)
private val historySymbols=listOf("gold-18k" to "طلای ۱۸ عیار","gold-24k" to "طلای ۲۴ عیار","gold-mesghal" to "مثقال طلا","coin-emami" to "سکه امامی","coin-half" to "نیم سکه","coin-quarter" to "ربع سکه","usd" to "دلار آزاد","xau" to "اونس جهانی")

class MainActivity:ComponentActivity(){ override fun onCreate(savedInstanceState:Bundle?){super.onCreate(savedInstanceState);setContent { AyyarApp() }} }

@OptIn(ExperimentalMaterial3Api::class)
@Composable fun AyyarApp(){
 var refresh by remember { mutableIntStateOf(0) }
 var historyRefresh by remember { mutableIntStateOf(0) }
 var selectedSymbol by remember { mutableStateOf("gold-18k") }
 var backtestRefresh by remember { mutableIntStateOf(0) }
 var backtestInterval by remember { mutableStateOf("60m") }
 var backtestFast by remember { mutableIntStateOf(20) }
 var backtestSlow by remember { mutableIntStateOf(50) }
 var backtestSpread by remember { mutableStateOf("0") }
 var atrBacktestRefresh by remember { mutableIntStateOf(0) }
 var strategyComparisonRefresh by remember { mutableIntStateOf(0) }
 var oosComparisonRefresh by remember { mutableIntStateOf(0) }
 var archiveRefresh by remember { mutableIntStateOf(0) }
 var compareRefresh by remember { mutableIntStateOf(0) }
 var walkForwardRefresh by remember { mutableIntStateOf(0) }
 var performanceRefresh by remember { mutableIntStateOf(0) }
 LaunchedEffect(Unit) { while (true) { delay(60000); refresh++ } }
 val snapshot by produceState<Result<List<QuoteUi>>?>(null, refresh) { value = runCatching { withContext(Dispatchers.IO) { fetchQuotes() } } }
 val ayarQuote by produceState<Result<AyarQuoteUi>?>(null, refresh) { value = runCatching { withContext(Dispatchers.IO) { fetchAyarQuote() } } }
 val marketHealth by produceState<Result<MarketDataHealthUi>?>(null, refresh) { value=runCatching { withContext(Dispatchers.IO) { fetchMarketDataHealth() } } }
 val paperMonitor by produceState<Result<PaperMonitorStatusUi>?>(null, refresh) { value=runCatching { withContext(Dispatchers.IO) { fetchPaperMonitorStatus() } } }
 val signal by produceState<Result<SignalUi>?>(null, refresh) { value = runCatching { withContext(Dispatchers.IO) { fetchLatestSignal() } } }
 val history by produceState<Result<HistoryUi>?>(null, selectedSymbol, historyRefresh) { value=runCatching { withContext(Dispatchers.IO) { fetchHistory(selectedSymbol) } } }
 val backtest by produceState<Result<BacktestUi>?>(null, backtestRefresh,backtestInterval,backtestFast,backtestSlow,backtestSpread) { if(backtestRefresh>0) value=runCatching { withContext(Dispatchers.IO) { fetchLiveBacktest(backtestInterval,backtestFast,backtestSlow,backtestSpread.toDoubleOrNull() ?: Double.NaN) } } }
 val atrRiskBacktest by produceState<Result<AtrRiskBacktestUi>?>(null,atrBacktestRefresh,backtestInterval,backtestSpread) { if(atrBacktestRefresh>0) value=runCatching { withContext(Dispatchers.IO) { fetchLiveAtrRiskBacktest(backtestInterval,backtestSpread.toDoubleOrNull()?:Double.NaN) } } }
 val strategyComparison by produceState<Result<StrategyComparisonUi>?>(null,strategyComparisonRefresh,backtestInterval,backtestFast,backtestSlow,backtestSpread) { if(strategyComparisonRefresh>0) value=runCatching { withContext(Dispatchers.IO) { fetchLiveStrategyComparison(backtestInterval,backtestFast,backtestSlow,backtestSpread.toDoubleOrNull()?:Double.NaN) } } }
 val oosComparison by produceState<Result<OosComparisonUi>?>(null,oosComparisonRefresh,backtestInterval,backtestFast,backtestSlow,backtestSpread) { if(oosComparisonRefresh>0) value=runCatching { withContext(Dispatchers.IO) { fetchLiveOosStrategyComparison(backtestInterval,backtestFast,backtestSlow,backtestSpread.toDoubleOrNull()?:Double.NaN) } } }
 val archivedSignals by produceState<Result<List<SignalHistoryRow>>?>(null, archiveRefresh) { if(archiveRefresh>0) value=runCatching { withContext(Dispatchers.IO) { fetchSignalHistory() } } }
 val comparison by produceState<Result<List<CompareRow>>?>(null, compareRefresh) { if(compareRefresh>0) value=runCatching { withContext(Dispatchers.IO) { fetchBacktestComparison() } } }
 val walkForward by produceState<Result<WalkForwardUi>?>(null, walkForwardRefresh,backtestSpread) { if(walkForwardRefresh>0) value=runCatching { withContext(Dispatchers.IO) { fetchWalkForward(backtestSpread.toDoubleOrNull() ?: Double.NaN) } } }
 val performance by produceState<Result<SignalPerformanceUi>?>(null, performanceRefresh) { if(performanceRefresh>0) value=runCatching { withContext(Dispatchers.IO) { fetchSignalPerformance() } } }
 MaterialTheme {
  var selectedTab by remember { mutableIntStateOf(0) }
  var selectedAnalysisTab by remember { mutableIntStateOf(0) }
  Scaffold(
   containerColor=bg,
   bottomBar={
    NavigationBar(containerColor=Color(0xFF0D141E),contentColor=gold,tonalElevation=0.dp,windowInsets=WindowInsets.navigationBars) {
     val navColors=NavigationBarItemDefaults.colors(selectedIconColor=gold,selectedTextColor=gold,indicatorColor=Color(0xFF302819),unselectedIconColor=muted,unselectedTextColor=muted)
     NavigationBarItem(selected=selectedTab==0,onClick={selectedTab=0},icon={Text(if(selectedTab==0) "◆" else "◇",fontSize=17.sp,fontWeight=FontWeight.Bold)},label={Text("بازار",fontSize=10.sp,fontWeight=if(selectedTab==0) FontWeight.Bold else FontWeight.Normal)},alwaysShowLabel=true,colors=navColors)
     NavigationBarItem(selected=selectedTab==1,onClick={selectedTab=1},icon={Text(if(selectedTab==1) "▣" else "▢",fontSize=17.sp)},label={Text("شبیه‌سازی",fontSize=10.sp,fontWeight=if(selectedTab==1) FontWeight.Bold else FontWeight.Normal)},alwaysShowLabel=true,colors=navColors)
     NavigationBarItem(selected=selectedTab==2,onClick={selectedTab=2},icon={Text(if(selectedTab==2) "⌁" else "∿",fontSize=19.sp,fontWeight=FontWeight.Bold)},label={Text("تحلیل",fontSize=10.sp,fontWeight=if(selectedTab==2) FontWeight.Bold else FontWeight.Normal)},alwaysShowLabel=true,colors=navColors)
     NavigationBarItem(selected=selectedTab==3,onClick={selectedTab=3},icon={Text(if(selectedTab==3) "◉" else "◎",fontSize=17.sp)},label={Text("ریسک",fontSize=10.sp,fontWeight=if(selectedTab==3) FontWeight.Bold else FontWeight.Normal)},alwaysShowLabel=true,colors=navColors)
    }
   }
  ) { innerPadding ->
   LazyColumn(Modifier.fillMaxSize().padding(innerPadding).padding(horizontal=16.dp,vertical=10.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
    item {
     Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween) {
      Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)) {
       Surface(shape=RoundedCornerShape(14.dp),color=Color(0xFF2A251B),modifier=Modifier.size(46.dp)) {
        Box(contentAlignment=Alignment.Center) { Text("A",color=gold,fontSize=25.sp,fontWeight=FontWeight.Black) }
       }
       Column(verticalArrangement=Arrangement.spacedBy(2.dp)) {
        Text("عیار هوشمند",color=Color.White,fontSize=21.sp,fontWeight=FontWeight.Bold)
        Text("AYYAR SMART TRADER  •  v${BuildConfig.VERSION_NAME}",color=muted,fontSize=9.sp)
       }
      }
      OutlinedButton(onClick={refresh++},contentPadding=PaddingValues(horizontal=12.dp,vertical=7.dp),shape=RoundedCornerShape(12.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFF3B414D))) {
       Text("↻  تازه‌سازی",color=gold,fontSize=11.sp)
      }
     }
     Spacer(Modifier.height(8.dp))
     Surface(color=Color(0xFF111923),shape=RoundedCornerShape(12.dp),modifier=Modifier.fillMaxWidth()) {
      Row(Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=10.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween) {
       Column(verticalArrangement=Arrangement.spacedBy(2.dp)) {
        Text(when(selectedTab){0->"بازار ایران";1->"معاملات آزمایشی";2->"مرکز تحلیل";else->"مدیریت سرمایه"},color=Color.White,fontSize=14.sp,fontWeight=FontWeight.SemiBold)
        Text(when(selectedTab){0->"تمرکز معاملاتی: صندوق طلای عیار";1->"محیط شبیه‌سازی • بدون سفارش واقعی";2->"تحلیل و ارزیابی داده‌ها";else->"کنترل ریسک و اندازه موقعیت"},color=muted,fontSize=10.sp)
       }
       Surface(color=Color(0xFF2A251B),shape=RoundedCornerShape(20.dp)) {
        Text("AYAR",modifier=Modifier.padding(horizontal=11.dp,vertical=6.dp),color=gold,fontSize=10.sp,fontWeight=FontWeight.Bold)
       }
      }
     }
    }
    if(selectedTab==0) {
         item {
          val quote = ayarQuote?.getOrNull()
          val quoteStatus = quote?.status ?: "UNAVAILABLE"
          val quoteColor = when(quoteStatus) {
           "LIVE" -> Color(0xFF78D6A0)
           "HISTORICAL" -> Color(0xFFE7B85D)
           "PARTIAL", "DISPLAY_ONLY" -> Color(0xFFE7B85D)
           else -> Color(0xFFFFB86B)
          }
          val quoteLabel = when(quoteStatus) {
           "LIVE" -> "داده زنده دریافت شد • هنوز مجوز سیگنال نیست"
           "HISTORICAL" -> "آخرین قیمت پایانی • تاریخی"
           "PARTIAL", "DISPLAY_ONLY" -> "داده ناقص / فقط نمایشی"
           else -> "قیمت معتبر عیار در دسترس نیست"
          }
          Card(colors=CardDefaults.cardColors(containerColor=Color(0xFF171D27)),shape=RoundedCornerShape(22.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFF514329))) {
           Column(Modifier.fillMaxWidth().padding(18.dp),verticalArrangement=Arrangement.spacedBy(10.dp)) {
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically) {
             Column(verticalArrangement=Arrangement.spacedBy(3.dp)) {
              Text("صندوق طلای عیار مفید",color=Color.White,fontWeight=FontWeight.Bold,fontSize=17.sp)
              Text("نماد معاملاتی اصلی • AYAR",color=muted,fontSize=11.sp)
             }
             Surface(color=Color(0xFF49351F),shape=RoundedCornerShape(30.dp)) {
              Text("بدون معامله",modifier=Modifier.padding(horizontal=12.dp,vertical=7.dp),color=Color(0xFFFFC078),fontSize=12.sp,fontWeight=FontWeight.Bold)
             }
            }
            Text(if (quoteStatus == "HISTORICAL") "WAIT  /  داده عیار تاریخی است؛ سیگنال مسدود" else if (quoteStatus == "UNAVAILABLE") "WAIT  /  قیمت معتبر عیار در دسترس نیست" else "WAIT  /  در انتظار تأیید شورای تحلیل",color=gold,fontSize=19.sp,fontWeight=FontWeight.ExtraBold)
            Surface(color=quoteColor.copy(alpha=0.10f),shape=RoundedCornerShape(10.dp)) {
             Column(Modifier.fillMaxWidth().padding(11.dp),verticalArrangement=Arrangement.spacedBy(5.dp)) {
              Text(quoteLabel,color=quoteColor,fontSize=11.sp,fontWeight=FontWeight.SemiBold)
              if(quote != null) {
               Text("${quote.price}  ${quote.unit}",color=Color.White,fontSize=20.sp,fontWeight=FontWeight.Bold)
               Text("${quote.priceLabel} • ${quote.source}",color=muted,fontSize=10.sp)
               Text("زمان دریافت/ثبت: ${quote.timestamp}",color=muted,fontSize=10.sp)
               if(quote.notice.isNotBlank()) Text(quote.notice,color=quoteColor,fontSize=10.sp)
              } else {
               Text(ayarQuote?.exceptionOrNull()?.message ?: "در حال دریافت داده مستقیم و بررسی اعتبار قیمت…",color=quoteColor,fontSize=11.sp)
              }
             }
            }
            Text("قیمت زنده، حتی در صورت دریافت، به‌تنهایی مجوز خرید یا فروش نیست. تا تأیید هویت، زمان‌مندی، واحد و خروجی شورای تحلیل، ورود/حدضرر/هدف غیرفعال می‌ماند.",color=Color(0xFFFFC078),fontSize=11.sp)
            Divider(color=Color(0xFF343B48))
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween) {
             Text("ورود",color=muted,fontSize=11.sp); Text("—",color=Color.White,fontSize=13.sp)
             Text("حد ضرر",color=muted,fontSize=11.sp); Text("—",color=Color.White,fontSize=13.sp)
             Text("هدف",color=muted,fontSize=11.sp); Text("—",color=Color.White,fontSize=13.sp)
            }
            Surface(color=Color(0xFF101722),shape=RoundedCornerShape(12.dp)) {
             Column(Modifier.fillMaxWidth().padding(12.dp),verticalArrangement=Arrangement.spacedBy(5.dp)) {
              Text("شورای تحلیل عیار",color=gold,fontWeight=FontWeight.SemiBold,fontSize=13.sp)
              Text("وضعیت هماهنگ‌کننده: WAIT • کنترل داده، تحلیل‌گر تکنیکال، ریزساختار و ممیزی ریسک",color=Color.White,fontSize=11.sp)
              Text("دریافت قیمت از منبع، با تأیید سیگنال معاملاتی یکسان نیست.",color=muted,fontSize=10.sp)
             }
            }
           }
          }
         }
         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text("وضعیت داده‌های بازار",color=muted); when { snapshot==null -> Text("در حال اتصال به سرور…",color=Color.White); snapshot!!.isFailure -> Text("سرور هنوز در دسترس نیست؛ قیمت ساختگی نمایش داده نمی‌شود.",color=Color(0xFFFFB86B)); else -> if (snapshot!!.getOrThrow().any { it.status=="LIVE" }) Text("اونس جهانی از منبع کوتاه‌عمر دریافت شد؛ قیمت‌های ایران فقط مرجع هستند.",color=Color(0xFF8FD6A8)) else if (snapshot!!.getOrThrow().any { it.status=="REFERENCE" }) Text("قیمت‌های ایران فقط مرجع هستند؛ منبع کوتاه‌عمر اونس فعلاً در دسترس نیست.",color=Color(0xFFFFB86B)) else Text("اتصال برقرار است؛ فعلاً قیمت معتبر در دسترس نیست.",color=Color(0xFFFFB86B)) }
            Button(onClick={refresh++},colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text("به‌روزرسانی قیمت‌ها")}
         } } }
         item { MarketDataHealthCard(marketHealth) }
         if(snapshot?.isSuccess==true){ items(snapshot!!.getOrThrow()){ q -> QuoteCard(q) } }
         item { Column(verticalArrangement=Arrangement.spacedBy(4.dp)) { Text("تاریخچه دارایی‌های مرجع",color=gold,fontWeight=FontWeight.Bold,fontSize=18.sp); Text("این نمودارها مربوط به بازارهای مرجع هستند؛ تاریخچه و سیگنال معاملاتی صندوق عیار محسوب نمی‌شوند.",color=muted,fontSize=10.sp,lineHeight=15.sp) } }
         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(14.dp),verticalArrangement=Arrangement.spacedBy(10.dp)){
            var expanded by remember { mutableStateOf(false) }
            ExposedDropdownMenuBox(expanded=expanded,onExpandedChange={expanded=it}) {
              OutlinedTextField(value=historySymbols.first{it.first==selectedSymbol}.second,onValueChange={},readOnly=true,label={Text("دارایی مرجع • غیرمعاملاتی")},modifier=Modifier.fillMaxWidth().menuAnchor())
              ExposedDropdownMenu(expanded=expanded,onDismissRequest={expanded=false}) { historySymbols.forEach { (id,label) -> DropdownMenuItem(text={Text(label)},onClick={selectedSymbol=id;expanded=false}) } }
            }
            when {
              history==null -> Text("در حال دریافت تاریخچه…",color=muted)
              history!!.isFailure -> Text("تاریخچه فعلاً دریافت نشد. اتصال یا پاسخ منبع داده را بررسی می‌کنم.",color=Color(0xFFFFB86B))
              history!!.getOrThrow().points.isEmpty() -> Text("داده تاریخی قابل‌نمایش در پاسخ منبع پیدا نشد؛ عددی ساخته نشده است.",color=Color(0xFFFFB86B))
              else -> {
                val h=history!!.getOrThrow()
                Text("${h.points.size} نقطه روزانه • ${h.points.first().date} تا ${h.points.last().date}",color=muted,fontSize=11.sp)
                HistoryChart(h.points)
                val indicators = remember(h.points) { calculateIndicators(h.points.map { it.value }) }
                Text("شاخص‌های تکنیکال روزانه",color=gold,fontWeight=FontWeight.Bold,fontSize=14.sp)
                if (indicators == null) {
                  Text("برای محاسبه شاخص‌ها حداقل ۵۰ نقطه معتبر لازم است.",color=Color(0xFFFFB86B),fontSize=12.sp)
                } else {
                  IndicatorRow("EMA 20",indicators.ema20)
                  IndicatorRow("EMA 50",indicators.ema50)
                  IndicatorRow("RSI 14",indicators.rsi14,2)
                  IndicatorRow("MACD",indicators.macd,4)
                  IndicatorRow("خط سیگنال MACD",indicators.signal,4)
                  IndicatorRow("هیستوگرام MACD",indicators.histogram,4)
                  Text("محاسبات بر اساس میانگین‌های روزانه منبع انجام شده‌اند؛ این شاخص‌ها به‌تنهایی سیگنال خرید یا فروش نیستند.",color=muted,fontSize=10.sp)
                }
                val first=h.points.first().value; val last=h.points.last().value
                val change=if(first!=0.0) (last-first)/first*100 else 0.0
                Text("تغییر بازه: ${String.format(Locale.US,"%.2f",change)}٪",color=if(change>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontWeight=FontWeight.Bold)
                h.points.takeLast(7).reversed().forEach { p -> Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Text(p.date,color=muted,fontSize=12.sp);Text(String.format(Locale.US,"%,.2f",p.value),color=Color.White,fontSize=12.sp)} }
                Text(h.note,color=muted,fontSize=10.sp)
     Text("این بررسی تک‌منبعی است؛ سیگنال فقط پس از توافق دو منبع مستقل معتبر می‌شود.",color=muted,fontSize=10.sp)
              }
            }
            OutlinedButton(onClick={historyRefresh++},modifier=Modifier.fillMaxWidth()){Text("تازه‌سازی تاریخچه")}
         } } }
    }
    if(selectedTab==1) {
         item {
          Card(colors=CardDefaults.cardColors(containerColor=Color(0xFF151D29)),shape=RoundedCornerShape(18.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFF293342))) {
           Column(Modifier.fillMaxWidth().padding(15.dp),verticalArrangement=Arrangement.spacedBy(6.dp)) {
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically) {
             Text("محیط معاملات آزمایشی",color=Color.White,fontSize=16.sp,fontWeight=FontWeight.Bold)
             Surface(color=Color(0xFF20352D),shape=RoundedCornerShape(20.dp)) {
              Text("بدون پول واقعی",modifier=Modifier.padding(horizontal=10.dp,vertical=5.dp),color=Color(0xFF8FD6A8),fontSize=10.sp,fontWeight=FontWeight.SemiBold)
             }
            }
            Text("ثبت و ارزیابی معاملات شبیه‌سازی‌شده برای سنجش روش‌ها؛ این محیط به کارگزاری متصل نیست و سفارش واقعی ارسال نمی‌کند.",color=muted,fontSize=10.sp,lineHeight=15.sp)
           }
          }
         }
         item { PaperMonitorHealthCard(paperMonitor) }
         item { PaperAccountCard(signal?.getOrNull()) }
    }
    if(selectedTab==2) {
         item {
          Card(colors=CardDefaults.cardColors(containerColor=Color(0xFF151D29)),shape=RoundedCornerShape(18.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFF293342))) {
           Column(Modifier.fillMaxWidth().padding(15.dp),verticalArrangement=Arrangement.spacedBy(5.dp)) {
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically) {
             Text("مرکز تحلیل عیار",color=Color.White,fontSize=16.sp,fontWeight=FontWeight.Bold)
             Surface(color=Color(0xFF2A251B),shape=RoundedCornerShape(20.dp)) {
              Text("پژوهشی",modifier=Modifier.padding(horizontal=10.dp,vertical=5.dp),color=gold,fontSize=10.sp,fontWeight=FontWeight.SemiBold)
             }
            }
            Text("بررسی سیگنال، آرشیو، عملکرد تاریخی و آزمون راهبردها؛ خروجی‌ها تا تأیید داده و کنترل ریسک صرفاً پژوهشی‌اند.",color=muted,fontSize=10.sp,lineHeight=15.sp)
           }
          }
         }
         item {
          ScrollableTabRow(selectedTabIndex=selectedAnalysisTab,edgePadding=0.dp,containerColor=Color(0xFF101722),contentColor=gold) {
           listOf("سیگنال","آرشیو","کارنامه","بک‌تست","مقایسه","Walk-forward").forEachIndexed { index,label ->
            Tab(selected=selectedAnalysisTab==index,onClick={selectedAnalysisTab=index},text={Text(label,maxLines=1)})
           }
          }
         }
         if(selectedAnalysisTab==1) {
         item { Text("سوابق سیگنال‌های ذخیره‌شده",color=gold,fontWeight=FontWeight.Bold,fontSize=18.sp) }
         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text("آرشیو پژوهشی سیگنال‌های اونس جهانی (XAUS) • غیرقابل استفاده برای معامله AYAR",color=Color.White,fontWeight=FontWeight.SemiBold)
            Text("ثبت بر اساس کندل بسته‌شده • نگهداری ۹۰ روزه • بدون اجرای سفارش",color=muted,fontSize=11.sp)
            when {
              archiveRefresh==0 -> Text("برای مشاهده سوابق، دکمه دریافت تاریخچه را بزن.",color=muted,fontSize=12.sp)
              archivedSignals==null -> Text("در حال دریافت سوابق…",color=muted)
              archivedSignals!!.isFailure -> Text("تاریخچه فعلاً در دسترس نیست.",color=Color(0xFFFFB86B),fontSize=12.sp)
              archivedSignals!!.getOrThrow().isEmpty() -> Text("هنوز سابقه‌ای ثبت نشده است؛ پس از ارزیابی موفق بازار ذخیره می‌شود.",color=muted,fontSize=12.sp)
              else -> archivedSignals!!.getOrThrow().take(20).forEach { row ->
                Column(Modifier.fillMaxWidth().padding(vertical=5.dp),verticalArrangement=Arrangement.spacedBy(3.dp)){
                  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                    Text(when(row.signal){"BUY"->"خرید";"SELL"->"فروش";else->"عدم معامله"},color=if(row.signal=="BUY") Color(0xFF8FD6A8) else if(row.signal=="SELL") Color(0xFFFF8D8D) else muted,fontWeight=FontWeight.Bold)
                    Text("امتیاز ${row.confidence}",color=muted,fontSize=11.sp)
                  }
                  Text("روند: ${row.trend} • ثبت: ${formatLocalTimestamp(row.recordedAt)}",color=muted,fontSize=10.sp)
                  if(row.entry.isNotBlank()) Text("ورود ${row.entry} | حدضرر ${row.stop} | هدف ${row.target}",color=Color.White,fontSize=11.sp)
                }
                Divider(color=Color(0xFF303746))
              }
            }
            OutlinedButton(onClick={archiveRefresh++},modifier=Modifier.fillMaxWidth()){Text("دریافت تاریخچه سیگنال‌ها")}
         } } }

         }
         if(selectedAnalysisTab==2) {
         item { Text("کارنامه واقعی سیگنال‌ها",color=gold,fontWeight=FontWeight.Bold,fontSize=18.sp) }
         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text("ارزیابی پس از صدور سیگنال با کندل‌های بسته‌شده",color=Color.White,fontWeight=FontWeight.SemiBold)
            Text("ورود فرضی در قیمت بازشدن کندل بعدی؛ افق‌های ۱، ۴ و ۲۴ کندلی",color=muted,fontSize=11.sp)
            when {
              performanceRefresh==0 -> Text("برای محاسبه نتایج واقعی سیگنال‌های آرشیوشده، دکمه زیر را بزن.",color=muted,fontSize=12.sp)
              performance==null -> Text("در حال ارزیابی نتایج سیگنال‌ها…",color=muted)
              performance!!.isFailure -> Text("کارنامه فعلاً قابل محاسبه نیست؛ داده کندل یا آرشیو در دسترس نیست.",color=Color(0xFFFFB86B),fontSize=12.sp)
              else -> {
                val p=performance!!.getOrThrow()
                val maximumScoredSamples=p.horizons.maxOfOrNull { it.scored } ?: 0
                Text("سیگنال جهت‌دار: ${p.directionalSignals} • در انتظار تکمیل: ${p.pending} • غیرقابل ارزیابی: ${p.unavailable}",color=muted,fontSize=11.sp)
                Text(
                  when {
                    maximumScoredSamples==0 -> "هنوز هیچ نتیجه بالغ و قابل ارزیابی ثبت نشده است؛ درصد برد نمایش داده نمی‌شود."
                    maximumScoredSamples<30 -> "نمونه‌ها فعلاً محدود است: حداکثر $maximumScoredSamples نتیجه. برای نمایش زمینه‌ای حداقل ۳۰ نتیجه لازم است."
                    else -> "تعداد نتایج به آستانه زمینه‌ای ۳۰ رسیده؛ این عدد به‌تنهایی اعتبار آماری یا سودآوری را ثابت نمی‌کند."
                  },
                  color=Color(0xFFFFB86B),fontSize=11.sp
                )
                p.horizons.forEach { h ->
                  Text("پس از ${h.horizon} کندل",color=gold,fontWeight=FontWeight.SemiBold,fontSize=13.sp)
                  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                    Text("نمونه: ${h.scored} • برد: ${h.wins} • باخت: ${h.losses}",color=muted,fontSize=11.sp)
                    Text(if(h.winRate==null) "—" else String.format(Locale.US,"%.1f%%",h.winRate),color=Color.White,fontSize=11.sp)
                  }
                  if(h.averageReturn!=null) {
                    IndicatorRow("میانگین بازده خالص",h.averageReturn)
                    IndicatorRow("میانگین حرکت مطلوب",h.averageFavorable?:0.0)
                    IndicatorRow("میانگین حرکت نامطلوب",h.averageAdverse?:0.0)
                  }
                }
                if(p.periods.isNotEmpty()) {
                  Divider(color=Color(0xFF343B48))
                  Text("ثبات عملکرد به تفکیک ماه (UTC)",color=gold,fontWeight=FontWeight.SemiBold,fontSize=13.sp)
                  p.periods.forEach { month ->
                    Text(month.period,color=Color.White,fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                    month.horizons.forEach { h ->
                      val net=h.averageNetReturn?.let { String.format(Locale.US,"%+.3f%%",it) } ?: "—"
                      Text("${h.horizon} کندل • ${h.scored} نمونه • بازده خالص: $net • ${if(h.sampleStatus=="DESCRIPTIVE_SAMPLE") "نمونه توصیفی" else "نمونه ناکافی"}",color=muted,fontSize=10.sp)
                    }
                  }
                }
                if(p.regimes.isNotEmpty()) {
                  Divider(color=Color(0xFF343B48))
                  Text("عملکرد در وضعیت‌های مختلف بازار",color=gold,fontWeight=FontWeight.SemiBold,fontSize=13.sp)
                  p.regimes.forEach { regime ->
                    val regimeName=when(regime.regime) {
                      "TRENDING" -> "رونددار"
                      "RANGE" -> "خنثی / نوسان محدود"
                      "HIGH_VOLATILITY" -> "نوسان بسیار بالا"
                      "TRANSITIONAL" -> "گذار / نامطمئن"
                      "INSUFFICIENT_DATA" -> "داده ناکافی"
                      else -> regime.regime
                    }
                    Text("$regimeName • ${if(regime.tradeable) "مجاز از نظر فیلتر رژیم" else "غیرمجاز / تشخیصی"}",color=Color.White,fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                    regime.horizons.forEach { h ->
                      val net=h.averageNetReturn?.let { String.format(Locale.US,"%+.3f%%",it) } ?: "—"
                      Text("${h.horizon} کندل • ${h.scored} نمونه • بازده خالص: $net • ${if(h.sampleStatus=="DESCRIPTIVE_SAMPLE") "نمونه توصیفی" else "نمونه ناکافی"}",color=muted,fontSize=10.sp)
                    }
                  }
                }
                if(p.confidenceBands.isNotEmpty()) {
                  Divider(color=Color(0xFF343B48))
                  Text("عملکرد بر اساس قدرت همگرایی تایم‌فریم‌ها",color=gold,fontWeight=FontWeight.SemiBold,fontSize=13.sp)
                  Text("امتیاز فنی ۱۵ دقیقه، یک‌ساعته و روزانه است؛ احتمال برد نیست.",color=muted,fontSize=10.sp)
                  p.confidenceBands.forEach { band ->
                    val bandName=when(band.band) {
                      "LOW_0_39" -> "ضعیف (۰ تا ۳۹)"
                      "MODERATE_40_59" -> "متوسط (۴۰ تا ۵۹)"
                      "STRONG_60_79" -> "قوی (۶۰ تا ۷۹)"
                      "VERY_STRONG_80_100" -> "بسیار قوی (۸۰ تا ۱۰۰)"
                      else -> "نامشخص"
                    }
                    Text(bandName,color=Color.White,fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                    band.horizons.forEach { h ->
                      val net=h.averageNetReturn?.let { String.format(Locale.US,"%+.3f%%",it) } ?: "—"
                      Text("${h.horizon} کندل • ${h.scored} نمونه • بازده خالص: $net • ${if(h.sampleStatus=="DESCRIPTIVE_SAMPLE") "نمونه توصیفی" else "نمونه ناکافی"}",color=muted,fontSize=10.sp)
                    }
                  }
                }
                Text("آخرین کندل ارزیابی: ${formatLocalTimestamp(p.lastCandle)}",color=muted,fontSize=10.sp)
                Text(p.warning,color=muted,fontSize=10.sp)
              }
            }
            OutlinedButton(onClick={performanceRefresh++},modifier=Modifier.fillMaxWidth()){Text(if(performanceRefresh==0) "محاسبه کارنامه سیگنال‌ها" else "به‌روزرسانی کارنامه")}
         } } }

         }
         if(selectedAnalysisTab==3) {
         item { Text("ارزیابی عملکرد استراتژی با داده واقعی",color=gold,fontWeight=FontWeight.Bold,fontSize=18.sp) }
         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text("بک‌تست EMA روی کندل‌های بسته‌شده اونس جهانی",color=Color.White,fontWeight=FontWeight.SemiBold)
            Text("تایم‌فریم و پارامترها را تغییر بده؛ فقط کندل‌های واقعی و تکمیل‌شده بررسی می‌شوند.",color=muted,fontSize=11.sp)
            var intervalExpanded by remember { mutableStateOf(false) }
            ExposedDropdownMenuBox(expanded=intervalExpanded,onExpandedChange={intervalExpanded=it}) {
              OutlinedTextField(value=when(backtestInterval){"15m"->"۱۵ دقیقه";"1d"->"روزانه";else->"۶۰ دقیقه"},onValueChange={},readOnly=true,label={Text("تایم‌فریم")},modifier=Modifier.fillMaxWidth().menuAnchor())
              ExposedDropdownMenu(expanded=intervalExpanded,onDismissRequest={intervalExpanded=false}) {
                listOf("15m" to "۱۵ دقیقه","60m" to "۶۰ دقیقه","1d" to "روزانه").forEach{(id,label)->DropdownMenuItem(text={Text(label)},onClick={backtestInterval=id;intervalExpanded=false})}
              }
            }
            Text("EMA سریع: $backtestFast",color=Color.White,fontSize=12.sp)
            Slider(value=backtestFast.toFloat(),onValueChange={backtestFast=it.toInt().coerceIn(3,backtestSlow-1)},valueRange=3f..59f,steps=55)
            Text("EMA کند: $backtestSlow",color=Color.White,fontSize=12.sp)
            Slider(value=backtestSlow.toFloat(),onValueChange={backtestSlow=it.toInt().coerceIn(backtestFast+1,100)},valueRange=4f..100f,steps=95)
            Text("ریسک ثابت ۱٪ • سرمایه فرضی ۱۰٬۰۰۰ • کارمزد ۱۰ و لغزش ۵ واحد پایه در هر سمت",color=muted,fontSize=10.sp)
            OutlinedTextField(value=backtestSpread,onValueChange={backtestSpread=it.filter{ch->ch.isDigit()||ch=='.'}.take(7)},label={Text("اسپرد کامل خرید و فروش (واحد پایه)")},singleLine=true,keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Decimal),modifier=Modifier.fillMaxWidth())
            Text("عدد ۰ یعنی اسپرد در محاسبه لحاظ نمی‌شود؛ مقدار واقعی بروکر را وارد کن. نیم اسپرد در هر سمت اعمال می‌شود.",color=muted,fontSize=10.sp)
            when {
              backtestRefresh==0 -> Text("برای دریافت داده واقعی و اجرای آزمون، دکمه زیر را بزن.",color=muted,fontSize=12.sp)
              backtest==null -> Text("در حال دریافت کندل‌ها و اجرای بک‌تست…",color=muted)
              backtest!!.isFailure -> Text("بک‌تست انجام نشد؛ منبع OHLC در دسترس نیست یا داده معتبر کافی ندارد.",color=Color(0xFFFFB86B),fontSize=12.sp)
              else -> {
                val b=backtest!!.getOrThrow()
                Text("بازده خالص: ${String.format(Locale.US,"%.2f",b.netReturnPct)}٪",color=if(b.netReturnPct>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=22.sp,fontWeight=FontWeight.Bold)
                IndicatorRow("سرمایه اولیه",b.startingCapital)
                IndicatorRow("ارزش نهایی",b.finalEquity)
                IndicatorRow("حداکثر افت سرمایه",b.maxDrawdownPct)
                Text("مدت طولانی‌ترین دوره زیر سقف قبلی: ${b.longestUnderwater} کندل • ${String.format(Locale.US,"%.1f",b.underwaterSharePct)}٪ زمان آزمون زیر سقف",color=muted,fontSize=10.sp)
                Text("Ulcer Index: ${String.format(Locale.US,"%.3f",b.ulcerIndexPct)}٪",color=muted,fontSize=10.sp)
                Text(if(b.maxDrawdownRecovered) "بازیابی افت بیشینه: ${b.recoveryCandles?:0} کندل • ${formatLocalTimestamp(b.recoveryAt)}" else "افت بیشینه تا پایان آزمون بازیابی نشده است.",color=if(b.maxDrawdownRecovered) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=10.sp)
                Divider(color=Color(0xFF343B48))
                Text("زنجیره معاملات زیان‌ده",color=gold,fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                Text("طولانی‌ترین زنجیره: ${b.longestLossStreak} معامله • زنجیره فعلی: ${b.currentLossStreak}",color=muted,fontSize=10.sp)
                Text("میانگین زیان: ${String.format(Locale.US,"%.2f",b.averageLoss)} • بدترین زنجیره: ${String.format(Locale.US,"%.2f",b.worstLossRunPnl)}",color=muted,fontSize=10.sp)
                IndicatorRow("تعداد معاملات بسته‌شده",b.closedTrades.toDouble(),0)
                IndicatorRow("درصد معاملات موفق",b.winRatePct)
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Text("Profit Factor",color=muted,fontSize=12.sp);Text(b.profitFactor,color=Color.White,fontSize=12.sp)}
                Text("${b.candleCount} کندل • XAUS • ${b.interval} • آخرین کندل: ${formatLocalTimestamp(b.lastCandle)}",color=muted,fontSize=10.sp)
                Text(b.warning,color=muted,fontSize=10.sp)
              }
            }
            Button(onClick={backtestRefresh++},modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text(if(backtestRefresh==0) "اجرای بک‌تست با داده زنده" else "اجرای دوباره بک‌تست")}
         } } }

         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text("مدل مستقل ATR با ریسک ثابت",color=gold,fontWeight=FontWeight.SemiBold,fontSize=15.sp)
            Text("ورود با تقاطع EMA؛ حد ضرر ۲ برابر ATR(14)، هدف ۱.۵ برابر فاصله حد ضرر و حجم بر اساس حداکثر ریسک ۱٪. معاملات بدون اهرم و با سقف موجودی نقدی شبیه‌سازی می‌شوند.",color=muted,fontSize=11.sp)
            when {
              atrBacktestRefresh==0 -> Text("برای اجرای مدل ATR روی داده واقعی همین تایم‌فریم، دکمه را بزن.",color=muted,fontSize=12.sp)
              atrRiskBacktest==null -> Text("در حال دریافت داده و اجرای مدل ATR…",color=muted)
              atrRiskBacktest!!.isFailure -> Text("مدل ATR اجرا نشد؛ داده واقعی کافی یا پیوسته در دسترس نیست.",color=Color(0xFFFFB86B),fontSize=12.sp)
              else -> {
                val a=atrRiskBacktest!!.getOrThrow()
                Text("بازده خالص: ${String.format(Locale.US,"%.2f",a.netReturnPct)}٪",color=if(a.netReturnPct>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=21.sp,fontWeight=FontWeight.Bold)
                IndicatorRow("سرمایه نهایی",a.finalEquity)
                IndicatorRow("حداکثر افت سرمایه",a.maxDrawdownPct)
                IndicatorRow("تعداد معاملات",a.closedTrades.toDouble(),0)
                IndicatorRow("درصد معاملات موفق",a.winRatePct)
                Text("Profit Factor: ${a.profitFactor} • طولانی‌ترین زنجیره زیان: ${a.longestLossStreak}",color=muted,fontSize=10.sp)
                Text("ریسک هر معامله: ${String.format(Locale.US,"%.2f",a.riskFraction*100)}٪ • حد ضرر: ${a.stopMultiple} ATR • هدف: ${a.rewardRisk}R",color=muted,fontSize=10.sp)
                Text("${a.candleCount} کندل • XAUS • ${a.interval} • آخرین کندل: ${formatLocalTimestamp(a.lastCandle)}",color=muted,fontSize=10.sp)
                Text(a.warning,color=muted,fontSize=10.sp)
              }
            }
            Button(onClick={atrBacktestRefresh++},modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text(if(atrBacktestRefresh==0) "اجرای مدل ATR با داده واقعی" else "اجرای دوباره مدل ATR")}
         } } }
         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text("مقایسه مستقیم EMA و ATR روی نمونه یکسان",color=gold,fontWeight=FontWeight.SemiBold,fontSize=15.sp)
            Text("هر دو مدل روی دقیقاً همان کندل‌ها، تایم‌فریم، سرمایه ۱۰٬۰۰۰ و هزینه معاملات اجرا می‌شوند. EMA از مدل پایه و ATR از ریسک ثابت ۱٪ استفاده می‌کند.",color=muted,fontSize=11.sp)
            when {
              strategyComparisonRefresh==0 -> Text("برای مقایسه منصفانه دو مدل، دکمه اجرا را بزن.",color=muted,fontSize=12.sp)
              strategyComparison==null -> Text("در حال اجرای دو مدل روی یک مجموعه داده…",color=muted)
              strategyComparison!!.isFailure -> Text("مقایسه انجام نشد؛ داده واقعی کافی یا پیوسته در دسترس نیست.",color=Color(0xFFFFB86B),fontSize=12.sp)
              else -> {
                val q=strategyComparison!!.getOrThrow()
                Text("EMA پایه",color=Color.White,fontWeight=FontWeight.SemiBold,fontSize=13.sp)
                Text("بازده خالص: ${String.format(Locale.US,"%+.2f",q.emaReturn)}٪ • افت سرمایه: ${String.format(Locale.US,"%.2f",q.emaDrawdown)}٪",color=if(q.emaReturn>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=12.sp)
                Text("سرمایه نهایی: ${String.format(Locale.US,"%.2f",q.emaEquity)} • معاملات: ${q.emaTrades} • موفقیت: ${String.format(Locale.US,"%.1f",q.emaWinRate)}٪ • PF: ${q.emaProfitFactor}",color=muted,fontSize=10.sp)
                Divider(color=Color(0xFF303746))
                Text("ATR با ریسک ثابت ۱٪",color=Color.White,fontWeight=FontWeight.SemiBold,fontSize=13.sp)
                Text("بازده خالص: ${String.format(Locale.US,"%+.2f",q.atrReturn)}٪ • افت سرمایه: ${String.format(Locale.US,"%.2f",q.atrDrawdown)}٪",color=if(q.atrReturn>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=12.sp)
                Text("سرمایه نهایی: ${String.format(Locale.US,"%.2f",q.atrEquity)} • معاملات: ${q.atrTrades} • موفقیت: ${String.format(Locale.US,"%.1f",q.atrWinRate)}٪ • PF: ${q.atrProfitFactor}",color=muted,fontSize=10.sp)
                Divider(color=Color(0xFF303746))
                Text("اختلاف ATR منهای EMA",color=gold,fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                Text("اختلاف بازده: ${String.format(Locale.US,"%+.2f",q.returnDelta)} واحد درصد • اختلاف افت سرمایه: ${String.format(Locale.US,"%+.2f",q.drawdownDelta)} واحد درصد",color=Color.White,fontSize=11.sp)
                Text("${q.candleCount} کندل مشترک • XAUS • ${q.interval} • آخرین کندل: ${formatLocalTimestamp(q.lastCandle)}",color=muted,fontSize=10.sp)
                Text(q.warning,color=muted,fontSize=10.sp)
              }
            }
            Button(onClick={strategyComparisonRefresh++},modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text("اجرای مقایسه منصفانه EMA و ATR")}
            Divider(color=Color(0xFF303746))
            Text("آزمون خارج از نمونه (۷۰٪ آموزش / ۳۰٪ آزمون)",color=gold,fontWeight=FontWeight.SemiBold,fontSize=13.sp)
            Text("پارامترها پیش از ورود به بخش آزمون ثابت می‌مانند؛ داده‌های آموزش فقط برای گرم‌کردن اندیکاتورها هستند و سود و زیان آن‌ها وارد نتیجه نمی‌شود.",color=muted,fontSize=11.sp)
            when {
              oosComparisonRefresh==0 -> Text("برای سنجش پایداری روی بخش دیده‌نشده داده‌ها، دکمه را بزن.",color=muted,fontSize=12.sp)
              oosComparison==null -> Text("در حال اجرای آزمون خارج از نمونه…",color=muted)
              oosComparison!!.isFailure -> Text("آزمون خارج از نمونه اجرا نشد؛ حداقل ۲۴۰ کندل پیوسته و معتبر لازم است.",color=Color(0xFFFFB86B),fontSize=12.sp)
              else -> {
                val o=oosComparison!!.getOrThrow()
                Text("بازه آزمون: ${o.testStart} تا ${o.testEnd} • ${o.candleCount} کندل",color=muted,fontSize=10.sp)
                Text("EMA: بازده ${String.format(Locale.US,"%+.2f",o.emaReturn)}٪ • افت ${String.format(Locale.US,"%.2f",o.emaDrawdown)}٪ • ${o.emaTrades} معامله • ${o.emaSample}",color=Color.White,fontSize=11.sp)
                Text("رژیم‌های EMA: ${o.emaRegimes}",color=muted,fontSize=10.sp)
                Text("ATR: بازده ${String.format(Locale.US,"%+.2f",o.atrReturn)}٪ • افت ${String.format(Locale.US,"%.2f",o.atrDrawdown)}٪ • ${o.atrTrades} معامله • ${o.atrSample}",color=Color.White,fontSize=11.sp)
                Text("رژیم‌های ATR: ${o.atrRegimes}",color=muted,fontSize=10.sp)
                Text(o.warning,color=muted,fontSize=10.sp)
              }
            }
            Button(onClick={oosComparisonRefresh++},modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text("اجرای آزمون خارج از نمونه EMA و ATR")}
         } } }
         }
         if(selectedAnalysisTab==4) {
         item { Text("مقایسه استراتژی‌ها و تایم‌فریم‌ها",color=gold,fontWeight=FontWeight.Bold,fontSize=18.sp) }
         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text("EMA 9/21 • EMA 12/26 • EMA 20/50",color=Color.White,fontWeight=FontWeight.SemiBold)
            Text("مقایسه روی کندل‌های واقعی ۱۵، ۳۰ و ۶۰ دقیقه و روزانه؛ سرمایه فرضی و هزینه یکسان",color=muted,fontSize=11.sp)
            when {
              compareRefresh==0 -> Text("برای مقایسه عملکرد تاریخی، دکمه اجرا را بزن.",color=muted,fontSize=12.sp)
              comparison==null -> Text("در حال دریافت داده و اجرای ۱۲ آزمون…",color=muted)
              comparison!!.isFailure -> Text("مقایسه فعلاً انجام نشد؛ داده معتبر کافی دریافت نشد.",color=Color(0xFFFFB86B),fontSize=12.sp)
              comparison!!.getOrThrow().isEmpty() -> Text("نتیجه قابل‌مقایسه‌ای موجود نیست.",color=muted)
              else -> comparison!!.getOrThrow().forEach { row ->
                Column(Modifier.fillMaxWidth().padding(vertical=4.dp),verticalArrangement=Arrangement.spacedBy(3.dp)){
                  Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                    Text("${row.interval} • EMA ${row.fast}/${row.slow}",color=Color.White,fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                    Text(if(row.status=="OK") "${String.format(Locale.US,"%.2f",row.returnPct)}٪" else "ناموجود",color=if(row.returnPct>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=12.sp)
                  }
                  if(row.status=="OK") Text("افت سرمایه ${String.format(Locale.US,"%.2f",row.drawdownPct)}٪ • ${row.trades} معامله • موفقیت ${String.format(Locale.US,"%.1f",row.winRate)}٪",color=muted,fontSize=10.sp)
                }
                Divider(color=Color(0xFF303746))
              }
            }
            Button(onClick={compareRefresh++},modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text("مقایسه استراتژی‌ها")}
            Text("تعداد کندل‌ها و طول نمونه در تایم‌فریم‌ها متفاوت است؛ این نتایج پیش‌بینی آینده نیستند و اجرای سفارش غیرفعال است.",color=muted,fontSize=10.sp)
         } } }

         }
         if(selectedAnalysisTab==5) {
         item { Text("آزمون خارج از نمونه Walk-forward",color=gold,fontWeight=FontWeight.Bold,fontSize=18.sp) }
         item { Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text("انتخاب استراتژی با داده‌های گذشته و ارزیابی روی بازه‌های بعدیِ دیده‌نشده",color=Color.White,fontWeight=FontWeight.SemiBold)
            Text("سه مرحله ارزیابی روی کندل‌های واقعی ۶۰ دقیقه‌ای؛ حداقل ۱۸۰ کندل لازم است. فرض اسپرد همان مقدار تب بک‌تست است: ${backtestSpread} واحد پایه.",color=muted,fontSize=11.sp)
            when {
              walkForwardRefresh==0 -> Text("برای اجرای آزمون مستقل، دکمه زیر را بزن.",color=muted,fontSize=12.sp)
              walkForward==null -> Text("در حال دریافت داده و اجرای سه مرحله آزمون…",color=muted)
              walkForward!!.isFailure -> Text("آزمون انجام نشد؛ داده معتبر کافی از منبع دریافت نشد.",color=Color(0xFFFFB86B),fontSize=12.sp)
              else -> {
                val w=walkForward!!.getOrThrow()
                Text("بازده ترکیبی خارج از نمونه: ${String.format(Locale.US,"%.2f",w.totalReturnPct)}٪",color=if(w.totalReturnPct>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=20.sp,fontWeight=FontWeight.Bold)
                IndicatorRow("بدترین افت سرمایه در یک مرحله",w.worstDrawdownPct)
                IndicatorRow("مجموع معاملات بسته‌شده",w.totalTrades.toDouble(),0)
                IndicatorRow("درصد برد کل",w.winRate)
                w.folds.forEach { fold ->
                  Column(Modifier.fillMaxWidth().padding(vertical=4.dp),verticalArrangement=Arrangement.spacedBy(3.dp)){
                    Text("مرحله ${fold.fold} • ${fold.strategy}",color=Color.White,fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                    Text("بازده ${String.format(Locale.US,"%.2f",fold.returnPct)}٪ • افت ${String.format(Locale.US,"%.2f",fold.drawdownPct)}٪ • ${fold.trades} معامله • برد ${String.format(Locale.US,"%.1f",fold.winRate)}٪",color=muted,fontSize=10.sp)
                    Text("${formatLocalTimestamp(fold.testStart)} تا ${formatLocalTimestamp(fold.testEnd)}",color=muted,fontSize=10.sp)
                  }
                  Divider(color=Color(0xFF303746))
                }
              }
            }
            Button(onClick={walkForwardRefresh++},modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text("اجرای آزمون خارج از نمونه")}
            Text("این آزمون تضمین سود نیست؛ داده آموزشی در سود و زیان دوره آزمون وارد نمی‌شود و سفارش واقعی اجرا نمی‌شود.",color=muted,fontSize=10.sp)
         } } }

         }
         if(selectedAnalysisTab==0) {
         item { Card(colors=CardDefaults.cardColors(containerColor=Color(0xFF151D29)),shape=RoundedCornerShape(20.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFF3A3324))){ Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(10.dp)){
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween){
             Text("تحلیل مرجع اونس جهانی",color=gold,fontWeight=FontWeight.Bold,fontSize=16.sp)
             Surface(color=Color(0xFF3A3324),shape=RoundedCornerShape(30.dp)){ Text("فقط مرجع",modifier=Modifier.padding(horizontal=10.dp,vertical=5.dp),color=gold,fontSize=10.sp,fontWeight=FontWeight.Bold) }
            }
            Text("این پنل سیگنال صندوق عیار نیست و مبنای خریدوفروش AYAR قرار نمی‌گیرد.",color=Color(0xFFFFC078),fontSize=11.sp,fontWeight=FontWeight.SemiBold)
            when {
              signal==null -> Text("در حال دریافت کندل‌های واقعی و ارزیابی بازار…",color=muted)
              signal!!.isFailure -> Text("دریافت سیگنال ناموفق بود؛ تا دریافت داده معتبر معامله‌ای پیشنهاد نمی‌شود.",color=Color(0xFFFFB86B))
              else -> {
                val s=signal!!.getOrThrow()
                Text(when(s.signal){"BUY"->"سیگنال خرید";"SELL"->"سیگنال فروش";else->"بدون معامله"},color=when(s.signal){"BUY"->Color(0xFF8FD6A8);"SELL"->Color(0xFFFF8D8D);else->Color(0xFFFFB86B)},fontSize=22.sp,fontWeight=FontWeight.Bold)
                Text("وضعیت داده: ${s.status}  •  روند ۶۰ دقیقه: ${s.trend}  •  امتیاز هم‌ترازی: ${s.confidence}/100",color=muted,fontSize=11.sp)
                Text("کنترل کیفیت سیگنال: ${s.qualityStatus}  •  ${s.qualityProgress}",color=if(s.qualityStatus=="PASSED") Color(0xFF8FD6A8) else Color(0xFFFFB86B),fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                Text("رژیم بازار ۶۰ دقیقه: ${s.regime}",color=if(s.regime=="TRENDING") Color(0xFF8FD6A8) else Color(0xFFFFB86B),fontWeight=FontWeight.SemiBold,fontSize=12.sp)
                Text(s.regimeReason,color=muted,fontSize=10.sp)
                Text("وضعیت تایم‌فریم‌ها: ${s.timeframes}",color=muted,fontSize=11.sp)
                if(s.qualityReasons.isNotBlank()) Text("دلایل عدم تأیید: ${s.qualityReasons}",color=Color(0xFFFFB86B),fontSize=11.sp)
                if(s.signal!="NO_TRADE"){
                  IndicatorRow("نقطه ورود",s.entry.toDoubleOrNull()?:Double.NaN,2)
                  IndicatorRow("حد ضرر",s.stop.toDoubleOrNull()?:Double.NaN,2)
                  IndicatorRow("حد سود",s.target.toDoubleOrNull()?:Double.NaN,2)
                }
                Text(s.reason,color=muted,fontSize=11.sp)
                Text("آخرین کندل بسته‌شده: ${formatLocalTimestamp(s.lastCandle)}",color=muted,fontSize=10.sp)
              }
            }
            Text("دارایی این تحلیل: XAUS (XAU/USD) • بازار مرجع جهانی، نه نماد AYAR. تا اتصال فید درون‌روزی مستقل و معتبر صندوق عیار، هیچ‌یک از این خروجی‌ها سیگنال قابل معامله برای بازار ایران نیست. امتیاز همگرایی احتمال موفقیت نیست؛ اجرای سفارش واقعی غیرفعال است.",color=muted,fontSize=11.sp)
         } } }

         }
         item { Text("منبع و زمان به‌روزرسانی کنار هر قیمت درج شده است. داده‌های شاخصی جایگزین قیمت اجرایی کارگزاری نیستند؛ تا زمان اتصال و آزمون داده کندلی درون‌روزی، سیگنال نوسان‌گیری و اجرای معامله غیرفعال می‌ماند.",color=muted,fontSize=11.sp) }
    }
    if(selectedTab==3) {
         item {
          Card(colors=CardDefaults.cardColors(containerColor=Color(0xFF151D29)),shape=RoundedCornerShape(18.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFF293342))) {
           Column(Modifier.fillMaxWidth().padding(15.dp),verticalArrangement=Arrangement.spacedBy(6.dp)) {
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically) {
             Text("مدیریت سرمایه و کنترل ریسک",color=Color.White,fontWeight=FontWeight.Bold,fontSize=16.sp)
             Surface(color=Color(0xFF49351F),shape=RoundedCornerShape(20.dp)) {
              Text("محافظه‌کارانه",modifier=Modifier.padding(horizontal=10.dp,vertical=5.dp),color=Color(0xFFFFC078),fontSize=10.sp,fontWeight=FontWeight.SemiBold)
             }
            }
            Text("محاسبه سناریو و اندازه موقعیت برای ارزیابی ریسک؛ این بخش سفارش واقعی ارسال نمی‌کند.",color=muted,fontSize=10.sp,lineHeight=15.sp)
           }
          }
         }
         item { RiskCalculator() }
    }
   }
  }
 }
}

@Composable private fun HistoryChart(points:List<HistoryPoint>){
 val values=points.map{it.value}; val low=values.minOrNull()?:0.0; val high=values.maxOrNull()?:1.0
 Canvas(Modifier.fillMaxWidth().height(150.dp).background(Color(0xFF10141C),RoundedCornerShape(12.dp)).padding(8.dp)){
   if(points.size>1 && high>low){
     val path=Path()
     points.forEachIndexed { i,p ->
       val x=size.width*i/(points.size-1).toFloat()
       val y=size.height-((p.value-low)/(high-low)).toFloat()*size.height
       if(i==0) path.moveTo(x,y) else path.lineTo(x,y)
     }
     drawPath(path,color=gold,style=androidx.compose.ui.graphics.drawscope.Stroke(width=3.dp.toPx()))
   }
 }
}

@Composable private fun QuoteCard(q:QuoteUi){
 val statusColor=when(q.status){"LIVE"->Color(0xFF78D6A0);"REFERENCE"->Color(0xFFE7B85D);"DISPLAY_ONLY"->Color(0xFFE7B85D);"STALE"->Color(0xFFE78B72);else->Color(0xFF9AA4B2)}
 val statusLabel=when(q.status){"LIVE"->"داده تازه";"REFERENCE"->"قیمت مرجع";"DISPLAY_ONLY"->"فقط نمایشی";"STALE"->"داده قدیمی";else->"ناموجود"}
 Card(colors=CardDefaults.cardColors(containerColor=Color(0xFF151D29)),shape=RoundedCornerShape(20.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFF252F3D))){
  Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(9.dp)){
   Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween){
    Column(verticalArrangement=Arrangement.spacedBy(2.dp)){
     Text(q.name,color=Color.White,fontWeight=FontWeight.Bold,fontSize=15.sp)
     Text(q.symbol,color=muted,fontSize=10.sp)
    }
    Surface(color=statusColor.copy(alpha=0.13f),shape=RoundedCornerShape(30.dp)){
     Row(Modifier.padding(horizontal=10.dp,vertical=6.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(5.dp)){
      Box(Modifier.size(6.dp).background(statusColor,RoundedCornerShape(50)))
      Text(statusLabel,color=statusColor,fontSize=10.sp,fontWeight=FontWeight.SemiBold)
     }
    }
   }
   Text(q.price,color=gold,fontSize=27.sp,fontWeight=FontWeight.Bold)
   val dataMeaning=when(q.status){
    "LIVE"->"داده تازه از منبع دریافت شده؛ تازه‌بودن قیمت به‌تنهایی مجوز صدور سیگنال نیست."
    "REFERENCE"->"این مقدار صرفاً مرجع مقایسه است و برای ورود یا خروج معاملاتی استفاده نمی‌شود."
    "DISPLAY_ONLY"->"این مقدار فقط جهت نمایش است؛ اعتبار معاملاتی آن تأیید نشده است."
    "STALE"->"داده قدیمی است؛ تا دریافت و اعتبارسنجی داده تازه، تصمیم معاملاتی ممنوع است."
    else->"قیمت معتبر در دسترس نیست؛ از این منبع برای تصمیم معاملاتی استفاده نکنید."
   }
   Surface(color=statusColor.copy(alpha=0.08f),shape=RoundedCornerShape(10.dp)){
    Text(dataMeaning,modifier=Modifier.fillMaxWidth().padding(10.dp),color=statusColor,fontSize=10.sp,lineHeight=15.sp)
   }
   Divider(color=Color(0xFF293342))
   Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){
    Column(verticalArrangement=Arrangement.spacedBy(3.dp)){
     Text("واحد: ${q.unit}",color=muted,fontSize=10.sp)
     Text("منبع: ${q.source}",color=muted,fontSize=10.sp)
    }
    Column(horizontalAlignment=Alignment.End,verticalArrangement=Arrangement.spacedBy(3.dp)){
     Text("آخرین دریافت",color=muted,fontSize=9.sp)
     Text(formatLocalTimestamp(q.timestamp),color=Color.White,fontSize=10.sp)
    }
   }
   Text("توجه: فقط داده معتبر و مختص AYAR می‌تواند پس از کنترل‌های شورای تحلیل وارد ارزیابی سیگنال شود.",color=muted,fontSize=9.sp,lineHeight=13.sp)
  }
 }
}

private fun formatLocalTimestamp(raw:String):String {
 if(raw.isBlank() || raw=="—") return "نامشخص"
 return try {
   val formatter=DateTimeFormatter.ofPattern("yyyy/MM/dd HH:mm:ss")
     .withZone(ZoneId.systemDefault())
   formatter.format(Instant.parse(raw))
 } catch (_:Exception) { raw }
}


private fun fetchBacktestComparison():List<CompareRow>{
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/backtest/ema-crossover/compare?symbol=xau").openConnection() as HttpURLConnection
 connection.requestMethod="GET";connection.connectTimeout=15000;connection.readTimeout=30000
 try {
   if(connection.responseCode !in 200..299) throw IllegalStateException("Comparison HTTP "+connection.responseCode)
   val root=JSONObject(connection.inputStream.bufferedReader().use{it.readText()})
   val intervals=root.optJSONArray("intervals")?:JSONArray()
   val rows=mutableListOf<CompareRow>()
   for(i in 0 until intervals.length()){
     val interval=intervals.getJSONObject(i)
     val results=interval.optJSONArray("results")?:JSONArray()
     for(j in 0 until results.length()){
       val item=results.getJSONObject(j)
       rows.add(CompareRow(interval.optString("interval"),item.optInt("fast_period"),item.optInt("slow_period"),
         item.optDouble("net_return_pct"),item.optDouble("max_drawdown_pct"),item.optInt("closed_trades"),
         item.optDouble("win_rate_pct"),item.optString("status","UNAVAILABLE")))
     }
   }
   return rows
 } finally {connection.disconnect()}
}

private fun fetchWalkForward(spreadBps:Double):WalkForwardUi{
 require(spreadBps.isFinite()&&spreadBps in 0.0..500.0){"اسپرد باید بین ۰ تا ۵۰۰ واحد پایه باشد."}
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/backtest/walk-forward/live?symbol=xau&interval=60m&spread_bps=$spreadBps").openConnection() as HttpURLConnection
 connection.requestMethod="GET";connection.connectTimeout=15000;connection.readTimeout=45000
 try {
   if(connection.responseCode !in 200..299) throw IllegalStateException("Walk-forward HTTP "+connection.responseCode)
   val root=JSONObject(connection.inputStream.bufferedReader().use{it.readText()})
   val array=root.optJSONArray("folds")?:JSONArray()
   val folds=(0 until array.length()).map { i ->
     val item=array.getJSONObject(i)
     WalkForwardFold(item.optInt("fold"),item.optString("selected_strategy"),
       item.optString("test_start"),item.optString("test_end"),
       item.optDouble("out_of_sample_return_pct"),item.optDouble("out_of_sample_drawdown_pct"),
       item.optInt("out_of_sample_trades"),item.optDouble("out_of_sample_win_rate_pct"))
   }
   return WalkForwardUi(root.optDouble("compounded_out_of_sample_return_pct"),
     root.optDouble("worst_fold_drawdown_pct"),root.optInt("total_out_of_sample_trades"),
     root.optDouble("aggregate_out_of_sample_win_rate_pct"),folds)
 } finally {connection.disconnect()}
}

private fun fetchSignalHistory():List<SignalHistoryRow>{
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/signals/history?limit=50").openConnection() as HttpURLConnection
 connection.requestMethod="GET";connection.connectTimeout=10000;connection.readTimeout=15000
 try {
   if(connection.responseCode !in 200..299) throw IllegalStateException("History HTTP "+connection.responseCode)
   val root=JSONObject(connection.inputStream.bufferedReader().use{it.readText()})
   val rows=root.optJSONArray("records")?:JSONArray()
   return (0 until rows.length()).map { i ->
     val item=rows.getJSONObject(i)
     fun value(key:String):String=if(item.isNull(key)) "" else item.optString(key,"")
     SignalHistoryRow(value("signal"),value("trend"),item.optInt("confidence"),
       value("recorded_at"),value("last_candle_at"),
       value("entry"),value("stop_loss"),value("take_profit"))
   }
 } finally {connection.disconnect()}
}

private fun fetchSignalPerformance():SignalPerformanceUi{
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/signals/performance").openConnection() as HttpURLConnection
 connection.requestMethod="GET";connection.connectTimeout=12000;connection.readTimeout=25000
 try {
   val stream=if(connection.responseCode in 200..299) connection.inputStream else connection.errorStream
   val root=JSONObject(stream.bufferedReader().use{it.readText()})
   if(connection.responseCode !in 200..299) throw IllegalStateException(root.optString("error","Performance unavailable"))
   val array=root.optJSONArray("horizons")?:JSONArray()
   val horizons=(0 until array.length()).map { i ->
     val h=array.getJSONObject(i)
     fun optional(key:String):Double?=if(h.isNull(key)) null else h.optDouble(key)
     SignalPerformanceHorizon(h.optInt("horizon_candles"),h.optInt("scored"),h.optInt("wins"),
       h.optInt("losses"),h.optInt("flats"),optional("win_rate_pct"),optional("average_return_pct"),
       optional("average_favorable_pct"),optional("average_adverse_pct"))
   }
   val periodArray=root.optJSONArray("period_breakdown")?:JSONArray()
   val periods=(0 until periodArray.length()).map { i ->
     val period=periodArray.getJSONObject(i)
     val metrics=period.optJSONObject("horizons")?:JSONObject()
     val periodHorizons=listOf(1,4,24).mapNotNull { horizon ->
       val metric=metrics.optJSONObject(horizon.toString())?:return@mapNotNull null
       val net=if(metric.isNull("average_net_return_pct")) null else metric.optDouble("average_net_return_pct")
       val win=if(metric.isNull("win_rate_pct")) null else metric.optDouble("win_rate_pct")
       SignalPerformancePeriodHorizon(horizon,metric.optInt("scored"),net,win,metric.optString("sample_status","INSUFFICIENT_SAMPLE"))
     }
     SignalPerformancePeriod(period.optString("period"),periodHorizons)
   }
   val regimeArray=root.optJSONArray("regime_breakdown")?:JSONArray()
   val regimes=(0 until regimeArray.length()).map { i ->
     val regime=regimeArray.getJSONObject(i)
     val metrics=regime.optJSONObject("horizons")?:JSONObject()
     val regimeHorizons=listOf(1,4,24).mapNotNull { horizon ->
       val metric=metrics.optJSONObject(horizon.toString())?:return@mapNotNull null
       val net=if(metric.isNull("average_net_return_pct")) null else metric.optDouble("average_net_return_pct")
       val win=if(metric.isNull("win_rate_pct")) null else metric.optDouble("win_rate_pct")
       SignalPerformancePeriodHorizon(horizon,metric.optInt("scored"),net,win,metric.optString("sample_status","INSUFFICIENT_SAMPLE"))
     }
     SignalPerformanceRegime(regime.optString("regime"),regime.optBoolean("tradeable"),regimeHorizons)
   }
   val confidenceArray=root.optJSONArray("confidence_breakdown")?:JSONArray()
   val confidenceBands=(0 until confidenceArray.length()).map { i ->
     val band=confidenceArray.getJSONObject(i)
     val metrics=band.optJSONObject("horizons")?:JSONObject()
     val bandHorizons=listOf(1,4,24).mapNotNull { horizon ->
       val metric=metrics.optJSONObject(horizon.toString())?:return@mapNotNull null
       val net=if(metric.isNull("average_net_return_pct")) null else metric.optDouble("average_net_return_pct")
       val win=if(metric.isNull("win_rate_pct")) null else metric.optDouble("win_rate_pct")
       SignalPerformancePeriodHorizon(horizon,metric.optInt("scored"),net,win,metric.optString("sample_status","INSUFFICIENT_SAMPLE"))
     }
     SignalPerformanceConfidence(band.optString("confidence_band"),bandHorizons)
   }
   return SignalPerformanceUi(horizons,periods,regimes,confidenceBands,root.optInt("directional_signals"),root.optInt("pending_count"),
     root.optInt("unavailable_count"),root.optString("market_last_candle_at",""),
     root.optString("warning","ارزیابی توصیفی است و تضمین سود نیست."))
 } finally {connection.disconnect()}
}

private fun fetchLiveStrategyComparison(interval:String,fastPeriod:Int,slowPeriod:Int,spreadBps:Double):StrategyComparisonUi{
  require(spreadBps.isFinite()&&spreadBps in 0.0..500.0){"اسپرد باید بین ۰ تا ۵۰۰ واحد پایه باشد."}
  require(fastPeriod>=2&&slowPeriod>fastPeriod){"دوره‌های EMA معتبر نیستند."}
  val url=URL(BuildConfig.API_BASE_URL+"/v1/backtest/strategy-comparison/live?symbol=xau&interval=$interval&starting_capital=10000&fee_bps=10&slippage_bps=5&spread_bps=$spreadBps&fast_period=$fastPeriod&slow_period=$slowPeriod&atr_period=14&atr_stop_multiple=2&reward_risk_multiple=1.5&risk_fraction=0.01")
  val connection=url.openConnection() as HttpURLConnection
  connection.requestMethod="GET";connection.connectTimeout=12000;connection.readTimeout=35000
  try {
    val stream=if(connection.responseCode in 200..299) connection.inputStream else connection.errorStream
    val root=JSONObject(stream.bufferedReader().use{it.readText()})
    if(connection.responseCode !in 200..299) throw IllegalStateException(root.optString("error","Strategy comparison unavailable"))
    val models=root.getJSONObject("models")
    val ema=models.getJSONObject("ema_crossover").getJSONObject("metrics")
    val atr=models.getJSONObject("atr_fixed_risk").getJSONObject("metrics")
    val delta=root.getJSONObject("difference_atr_minus_ema")
    return StrategyComparisonUi(root.optString("market_interval",interval),root.optInt("candle_count"),
      root.optString("market_last_candle_at",""),root.optDouble("starting_capital",10000.0),
      ema.optDouble("final_equity"),ema.optDouble("net_return_pct"),ema.optDouble("max_drawdown_pct"),
      ema.optInt("closed_trades"),ema.optDouble("win_rate_pct"),ema.opt("profit_factor")?.toString()?:"—",
      atr.optDouble("final_equity"),atr.optDouble("net_return_pct"),atr.optDouble("max_drawdown_pct"),
      atr.optInt("closed_trades"),atr.optDouble("win_rate_pct"),atr.opt("profit_factor")?.toString()?:"—",
      delta.optDouble("net_return_pct"),delta.optDouble("max_drawdown_pct"),
      root.optString("interpretation_note","مقایسه پژوهشی است و پیش‌بینی عملکرد آینده نیست."))
  } finally {connection.disconnect()}
}

private fun fetchLiveOosStrategyComparison(interval:String,fastPeriod:Int,slowPeriod:Int,spreadBps:Double):OosComparisonUi{
  require(spreadBps.isFinite()&&spreadBps in 0.0..500.0){"اسپرد باید بین ۰ تا ۵۰۰ واحد پایه باشد."}
  require(fastPeriod>=2&&slowPeriod>fastPeriod){"دوره‌های EMA معتبر نیستند."}
  val url=URL(BuildConfig.API_BASE_URL+"/v1/backtest/strategy-comparison/oos/live?symbol=xau&interval=$interval&starting_capital=10000&fee_bps=10&slippage_bps=5&spread_bps=$spreadBps&fast_period=$fastPeriod&slow_period=$slowPeriod&atr_period=14&atr_stop_multiple=2&reward_risk_multiple=1.5&risk_fraction=0.01")
  val connection=url.openConnection() as HttpURLConnection
  connection.requestMethod="GET";connection.connectTimeout=12000;connection.readTimeout=45000
  try {
    val stream=if(connection.responseCode in 200..299) connection.inputStream else connection.errorStream
    val root=JSONObject(stream.bufferedReader().use{it.readText()})
    if(connection.responseCode !in 200..299) throw IllegalStateException(root.optString("error","Out-of-sample comparison unavailable"))
    val models=root.getJSONObject("models")
    fun regimeSummary(model:JSONObject):String {
      val buckets=model.optJSONObject("regime_diagnostics")?.optJSONArray("buckets")?:return "داده‌ای نیست"
      return (0 until buckets.length()).map { index ->
        val bucket=buckets.getJSONObject(index)
        "${bucket.optString("regime")}:${bucket.optInt("trade_count")} معامله/${bucket.optInt("bars")} کندل"
      }.joinToString("، ").ifBlank{"داده‌ای نیست"}
    }
    val ema=models.getJSONObject("ema_crossover")
    val atr=models.getJSONObject("atr_fixed_risk")
    val em=ema.getJSONObject("metrics")
    val am=atr.getJSONObject("metrics")
    return OosComparisonUi(root.optString("market_interval",interval),root.optInt("test_candles"),
      root.optString("out_of_sample_start",""),root.optString("out_of_sample_end",""),
      em.optDouble("net_return_pct"),em.optDouble("max_drawdown_pct"),em.optInt("closed_trades"),
      em.optString("sample_status","INSUFFICIENT_SAMPLE"),regimeSummary(ema),
      am.optDouble("net_return_pct"),am.optDouble("max_drawdown_pct"),am.optInt("closed_trades"),
      am.optString("sample_status","INSUFFICIENT_SAMPLE"),regimeSummary(atr),
      root.optString("methodology_note","آزمون تاریخی است و پیش‌بینی عملکرد آینده نیست."))
  } finally {connection.disconnect()}
}

private fun fetchLiveAtrRiskBacktest(interval:String,spreadBps:Double):AtrRiskBacktestUi{
  require(spreadBps.isFinite()&&spreadBps in 0.0..500.0){"اسپرد باید بین ۰ تا ۵۰۰ واحد پایه باشد."}
  val url=URL(BuildConfig.API_BASE_URL+"/v1/backtest/atr-risk/live?symbol=xau&interval=$interval&risk_fraction=0.01&atr_stop_multiple=2&reward_risk_multiple=1.5&spread_bps=$spreadBps")
  val connection=url.openConnection() as HttpURLConnection
  connection.requestMethod="GET";connection.connectTimeout=12000;connection.readTimeout=30000
  try {
    val stream=if(connection.responseCode in 200..299) connection.inputStream else connection.errorStream
    val root=JSONObject(stream.bufferedReader().use{it.readText()})
    if(connection.responseCode !in 200..299) throw IllegalStateException(root.optString("error","ATR backtest unavailable"))
    val streak=root.optJSONObject("loss_streak_diagnostics")?:JSONObject()
    return AtrRiskBacktestUi(root.optString("market_interval",interval),root.optInt("candle_count"),
      root.optDouble("starting_capital"),root.optDouble("final_equity"),root.optDouble("net_return_pct"),
      root.optDouble("max_drawdown_pct"),root.optInt("closed_trades"),root.optDouble("win_rate_pct"),
      root.opt("profit_factor")?.toString()?: "—",streak.optInt("longest_consecutive_losses"),
      root.optDouble("risk_fraction",0.01),root.optDouble("atr_stop_multiple",2.0),
      root.optDouble("reward_risk_ratio",1.5),root.optString("market_last_candle_at",""),
      root.optString("warning","ارزیابی پژوهشی است و تضمین‌کننده عملکرد آینده نیست."))
  } finally {connection.disconnect()}
}

private fun fetchLiveBacktest(interval:String,fastPeriod:Int,slowPeriod:Int,spreadBps:Double):BacktestUi{
 require(spreadBps.isFinite()&&spreadBps in 0.0..500.0){"اسپرد باید بین ۰ تا ۵۰۰ واحد پایه باشد."}
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/paper-trading/backtest").openConnection() as HttpURLConnection
 connection.requestMethod="POST";connection.connectTimeout=12000;connection.readTimeout=30000
 connection.doOutput=true
 connection.setRequestProperty("Content-Type","application/json")
 try {
   val request=JSONObject().put("symbol","xau").put("interval",interval)
     .put("fast_period",fastPeriod).put("slow_period",slowPeriod)
     .put("starting_capital",10000).put("risk_fraction",0.01)
     .put("contract_value_per_price_unit",1).put("fee_bps",10).put("slippage_bps",5).put("spread_bps",spreadBps)
   connection.outputStream.use{it.write(request.toString().toByteArray(Charsets.UTF_8))}
   val stream=if(connection.responseCode in 200..299) connection.inputStream else connection.errorStream
   val root=JSONObject(stream.bufferedReader().use{it.readText()})
   if(connection.responseCode !in 200..299) throw IllegalStateException(root.optString("error","Backtest unavailable"))
   val warning=listOf(root.optString("warning"),root.optString("history_note"))
     .filter{it.isNotBlank()&&it!="null"}.joinToString(" ")
   val dd=root.optJSONObject("drawdown_diagnostics")?:JSONObject()
   val recovered=dd.optBoolean("max_drawdown_recovered",false)
   val recoveryCandles=if(dd.isNull("max_drawdown_recovery_candles")) null else dd.optInt("max_drawdown_recovery_candles")
   val streak=root.optJSONObject("streak_diagnostics")?:JSONObject()
   return BacktestUi(root.optString("interval","60m"),root.optInt("candle_count",root.optJSONObject("data_quality")?.optInt("candle_count")?:0),
     root.optDouble("starting_capital"),root.optDouble("final_equity"),
     root.optDouble("net_return_pct"),root.optDouble("max_drawdown_pct"),
     dd.optInt("longest_underwater_candles"),dd.optDouble("underwater_candle_share_pct"),dd.optDouble("ulcer_index_pct"),
     recovered,recoveryCandles,dd.optString("max_drawdown_recovery_at",""),
     streak.optInt("longest_consecutive_losses"),streak.optInt("current_consecutive_losses"),
     streak.optDouble("worst_consecutive_loss_run_pnl"),streak.optDouble("average_loss"),
     root.optInt("closed_trades"),root.optDouble("win_rate_pct"),"در این نسخه محاسبه نشده",
     root.optString("last_candle_at",""),warning.ifBlank{"آزمون پژوهشی؛ نتیجه تضمین‌کننده عملکرد آینده نیست."})
 } finally { connection.disconnect() }
}

private fun fetchLatestSignal():SignalUi{
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/signals/multi-timeframe?symbol=xau").openConnection() as HttpURLConnection
 connection.requestMethod="GET"; connection.connectTimeout=12000; connection.readTimeout=15000
 try {
   val responseCode=connection.responseCode
   val stream=if(responseCode in 200..299) connection.inputStream else connection.errorStream
   val root=JSONObject(stream.bufferedReader().use{it.readText()})
   val reasons=root.optJSONArray("reasons") ?: JSONArray()
   var reason=if(root.has("reason") && !root.isNull("reason")) root.optString("reason") else
     (0 until reasons.length()).joinToString(" • "){reasons.optString(it)}
   fun number(key:String):String {
     val value=root.optDouble(key,Double.NaN)
     return if(value.isFinite()&&value>0) String.format(Locale.US,"%.2f",value) else "—"
   }
   val timeframes=root.optJSONObject("timeframes") ?: JSONObject()
   val short=timeframes.optJSONObject("15m")?.optString("signal","—") ?: "—"
   val hourly=timeframes.optJSONObject("60m")?.optString("signal","—") ?: "—"
   val daily=timeframes.optJSONObject("1d")?.optString("trend","—") ?: "—"
   val quality=root.optJSONObject("signal_quality")
   val blocked=quality?.optJSONArray("blocked_reasons") ?: JSONArray()
   val blockedText=(0 until blocked.length()).joinToString(" • "){blocked.optString(it)}
   val progress=if(quality!=null) "${quality.optInt("passed_checks")}/${quality.optInt("required_checks")} کنترل کیفیت" else "کنترل کیفیت نامشخص"
   val stability=root.optJSONObject("signal_stability")
   val sources=root.optJSONArray("market_sources") ?: JSONArray()
   val sourceEvidence=(0 until sources.length()).mapNotNull { index ->
     val source=sources.optJSONObject(index) ?: return@mapNotNull null
     val consensus=source.optJSONObject("source_consensus")
     val dataQuality=source.optJSONObject("data_quality")
     SignalSourceEvidence(
       interval=source.optString("interval",""),
       marketStatus=source.optString("market_status",""),
       analysisReady=source.optBoolean("analysis_ready",false),
       sourceQuality=source.optString("source_quality",""),
       consensusStatus=consensus?.optString("status","") ?: "",
       latestTimestampMatch=consensus?.optBoolean("latest_timestamp_match",false) ?: false,
       overlapCandles=consensus?.optInt("overlap_candles",0) ?: 0,
       maxOhlcSpreadPct=consensus?.optDouble("max_ohlc_spread_pct",Double.NaN) ?: Double.NaN,
       dataQualityStatus=dataQuality?.optString("status","") ?: ""
     )
   }
   val rawSignal=root.optString("signal","NO_TRADE")
   val signalVerified=SignalEligibility.isEligible(
     SignalGateEvidence(
       httpStatus=responseCode,
       signal=rawSignal,
       serverEligible=root.optBoolean("signal_eligible",false),
       marketDataStatus=root.optString("market_data_status",""),
       signalQualityStatus=quality?.optString("status","") ?: "",
       executionEnabledFieldPresent=root.has("execution_enabled"),
       executionEnabled=root.optBoolean("execution_enabled",true),
       stabilityStatus=stability?.optString("status","") ?: "",
       stabilityConfirmed=stability?.optBoolean("confirmed",false) ?: false,
       confirmations=stability?.optInt("confirmations",0) ?: 0,
       requiredConfirmations=stability?.optInt("required_confirmations",0) ?: 0,
       entry=root.optDouble("entry",Double.NaN),
       stopLoss=root.optDouble("stop_loss",Double.NaN),
       takeProfit=root.optDouble("take_profit",Double.NaN),
       sources=sourceEvidence
     )
   )
   val displayedSignal=if(signalVerified) rawSignal else "NO_TRADE"
   if(rawSignal in setOf("BUY","SELL")&&!signalVerified)
     reason="تأیید کامل تازگی، اجماع منابع و پایداری سیگنال دریافت نشد؛ معامله مسدود شد."
   val timeframeDetails=listOf("15m" to short,"60m" to hourly,"1D" to daily).joinToString("  •  "){ "${it.first}: ${it.second}" }
   return SignalUi(displayedSignal,if(signalVerified) root.optString("signal_id","") else "",if(signalVerified) root.optInt("confidence",0) else 0,
     root.optString("trend","UNKNOWN"),if(signalVerified) number("entry") else "—",
     if(signalVerified) number("stop_loss") else "—",if(signalVerified) number("take_profit") else "—",
     root.optString("last_candle_at",""),
     if(responseCode in 200..299) root.optString("market_data_status",root.optString("data_status","UNKNOWN")) else "UNAVAILABLE",
     reason.ifBlank{"شرایط ورود کامل نیست؛ فعلاً معامله نکن."},
     timeframeDetails,
     root.optJSONObject("market_regime")?.optString("status","UNKNOWN") ?: "UNKNOWN",
     root.optJSONObject("market_regime")?.optString("reason","رژیم بازار مشخص نیست؛ احتیاط کنید.") ?: "رژیم بازار مشخص نیست؛ احتیاط کنید.",
     if(signalVerified) "PASSED" else quality?.optString("status","UNKNOWN") ?: "UNKNOWN",
     blockedText,progress)
 } finally { connection.disconnect() }
}


@Composable private fun MarketDataHealthCard(result:Result<MarketDataHealthUi>?){
 Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){
  Column(Modifier.fillMaxWidth().padding(14.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
   Text("سلامت داده‌های تحلیلی اونس",color=gold,fontWeight=FontWeight.Bold)
   when {
    result==null -> Text("در حال بررسی تازگی و کیفیت کندل‌ها…",color=muted,fontSize=12.sp)
    result.isFailure -> {
     Text("داده OHLC معتبر در دسترس نیست؛ تحلیل قابل اتکا نیست.",color=Color(0xFFFFB86B),fontWeight=FontWeight.SemiBold,fontSize=12.sp)
     Text(result.exceptionOrNull()?.message ?: "خطای دریافت اطلاعات",color=muted,fontSize=10.sp)
    }
    else -> {
     val h=result.getOrThrow()
     val clean=h.status=="LIVE" && h.quality=="CLEAN"
     Text(if(clean) "داده تازه و بدون شکاف شناسایی‌شده" else if(h.quality=="GAPS_DETECTED") "هشدار: در توالی کندل‌ها شکاف وجود دارد" else "وضعیت داده نیازمند بررسی",color=if(clean) Color(0xFF8FD6A8) else Color(0xFFFFB86B),fontWeight=FontWeight.SemiBold,fontSize=12.sp)
     Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Text("منبع / بازه",color=muted,fontSize=11.sp);Text(h.provider+" • "+h.interval,color=Color.White,fontSize=11.sp)}
     Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Text("تعداد کندل معتبر",color=muted,fontSize=11.sp);Text(h.candleCount.toString(),color=Color.White,fontSize=11.sp)}
     Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Text("سن آخرین کندل",color=muted,fontSize=11.sp);Text(if(h.ageSeconds<60) h.ageSeconds.toString()+" ثانیه" else (h.ageSeconds/60).toString()+" دقیقه",color=Color.White,fontSize=11.sp)}
     Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){Text("شکاف / بازه ازدست‌رفته",color=muted,fontSize=11.sp);Text(h.gapCount.toString()+" / "+h.missingIntervals.toString(),color=if(h.gapCount==0) Color.White else Color(0xFFFFB86B),fontSize=11.sp)}
     if(h.largestGap>0) Text("بزرگ‌ترین شکاف: "+h.largestGap+" بازه",color=Color(0xFFFFB86B),fontSize=10.sp)
     Text("آخرین کندل بسته‌شده: "+formatLocalTimestamp(h.lastCandle),color=muted,fontSize=10.sp)
     Text(h.note,color=muted,fontSize=10.sp)
    }
   }
  }
 }
}

private fun fetchMarketDataHealth():MarketDataHealthUi{
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/market/candles?symbol=xau&interval=60m").openConnection() as HttpURLConnection
 connection.requestMethod="GET";connection.connectTimeout=10000;connection.readTimeout=15000
 try {
  val code=connection.responseCode
  val stream=if(code in 200..299) connection.inputStream else connection.errorStream
  val root=JSONObject(stream.bufferedReader().use{it.readText()})
  if(code !in 200..299) throw IllegalStateException(root.optString("error","OHLC unavailable"))
  val quality=root.optJSONObject("data_quality")?:JSONObject()
  return MarketDataHealthUi(root.optString("status","UNKNOWN"),quality.optString("status","UNKNOWN"),
   root.optString("provider","—"),root.optString("interval","60m"),
   quality.optInt("candle_count",root.optJSONArray("candles")?.length()?:0),
   root.optLong("age_seconds",-1L),quality.optInt("gap_count",0),quality.optInt("missing_intervals",0),
   quality.optInt("largest_gap_intervals",0),root.optString("last_candle_at",""),
   quality.optString("note",root.optString("note","گزارش کیفیت از سرویس داده دریافت شد.")))
 } finally {connection.disconnect()}
}

private fun fetchPaperMonitorStatus():PaperMonitorStatusUi{
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/paper/monitor/status").openConnection() as HttpURLConnection
 connection.requestMethod="GET";connection.connectTimeout=7000;connection.readTimeout=7000
 try{
  if(connection.responseCode !in 200..299) throw IllegalStateException("Monitor status HTTP "+connection.responseCode)
  val root=JSONObject(connection.inputStream.bufferedReader().use{it.readText()})
  val monitor=root.optJSONObject("monitor")?:JSONObject()
  return PaperMonitorStatusUi(root.optString("status","NOT_RUN"),
   monitor.optString("provider",""),monitor.optString("interval",root.optString("monitor_interval","")),
   monitor.optInt("accounts_checked"),monitor.optInt("trades_processed"),monitor.optInt("closed_trades"),
   monitor.optString("candle_at",""),monitor.optString("completed_at",""),
   monitor.optString("error",""),monitor.optString("mode",root.optString("mode","PAPER_ONLY")))
 }finally{connection.disconnect()}
}

@Composable private fun PaperMonitorHealthCard(state:Result<PaperMonitorStatusUi>?){
 Card(colors=CardDefaults.cardColors(containerColor=Color(0xFF151D29)),shape=RoundedCornerShape(18.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFF293342))){
  Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
   Text("سلامت پایش خودکار معاملات",color=gold,fontWeight=FontWeight.Bold,fontSize=16.sp)
   when{
    state==null -> Text("در حال دریافت وضعیت موتور پایش…",color=muted,fontSize=12.sp)
    state.isFailure -> Text("وضعیت موتور دریافت نشد؛ اتصال سرور را بررسی کن.",color=Color(0xFFFFB86B),fontSize=12.sp)
    else -> {
     val s=state.getOrThrow()
     val healthy=s.status=="OK"||s.status=="IDLE"
     Text(when(s.status){"OK"->"آخرین اجرا موفق بود";"IDLE"->"موتور فعال است؛ هنوز حسابی برای پایش ثبت نشده";"ERROR"->"آخرین اجرای پایش با خطا مواجه شد";else->"هنوز اجرای موفقی ثبت نشده است"},
      color=if(healthy) Color(0xFF8FD6A8) else Color(0xFFFFB86B),fontWeight=FontWeight.SemiBold,fontSize=13.sp)
     Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
      Text("حساب‌های بررسی‌شده: ${s.accountsChecked}",color=muted,fontSize=11.sp)
      Text("معاملات بررسی‌شده: ${s.tradesProcessed}",color=muted,fontSize=11.sp)
     }
     Text("معاملات بسته‌شده در آخرین اجرا: ${s.closedTrades}",color=Color.White,fontSize=12.sp)
     if(s.completedAt.isNotBlank()) Text("آخرین بررسی: ${formatLocalTimestamp(s.completedAt)}",color=muted,fontSize=10.sp)
     if(s.candleAt.isNotBlank()) Text("آخرین کندل بازار: ${formatLocalTimestamp(s.candleAt)}",color=muted,fontSize=10.sp)
     if(s.error.isNotBlank()) Text(s.error,color=Color(0xFFFFB86B),fontSize=10.sp)
     Text("زمان‌بندی هر ۵ دقیقه • تحلیل بر اساس کندل کامل ۱۵ دقیقه‌ای • فقط معاملات آزمایشی",
      color=muted,fontSize=10.sp)
    }
   }
  }
 }
}

private fun fetchAyarQuote(): AyarQuoteUi {
    val apiResult = runCatching {
        val connection = URL(BuildConfig.API_BASE_URL + "/v1/market/ayar").openConnection() as HttpURLConnection
        connection.requestMethod = "GET"
        connection.connectTimeout = 5000
        connection.readTimeout = 7000
        try {
            if (connection.responseCode !in 200..299) throw IllegalStateException("AYAR HTTP " + connection.responseCode)
            val root = JSONObject(connection.inputStream.bufferedReader().use { it.readText() })
            val rawPrice = if (root.isNull("price")) null else root.optDouble("price")
            if (rawPrice == null || !rawPrice.isFinite() || rawPrice <= 0 ||
                root.optString("status") !in setOf("LIVE", "PARTIAL", "DISPLAY_ONLY")
            ) throw IllegalStateException("AYAR API quote unavailable")
            AyarQuoteUi(
                root.optString("name", "صندوق طلای عیار"),
                String.format(Locale.US, "%,.2f", rawPrice),
                root.optString("unit", "تومان/واحد"),
                root.optString("source", "TSETMC"),
                root.optString("status", "UNAVAILABLE"),
                root.optString("timestamp", "—"),
                root.optString("notice", ""),
                root.optString("price_label", "قیمت آخرین معامله")
            )
        } finally { connection.disconnect() }
    }
    apiResult.getOrNull()?.let { return it }
    return fetchAyarQuoteDirectFromTsetmc()
}

private fun fetchAyarQuoteDirectFromTsetmc(): AyarQuoteUi {
    val base = "https://cdn.tsetmc.com/api/"
    fun getJson(path: String, connectTimeoutMs: Int = 5000, readTimeoutMs: Int = 7000): JSONObject {
        val connection = URL(base + path).openConnection() as HttpURLConnection
        connection.requestMethod = "GET"
        connection.connectTimeout = connectTimeoutMs
        connection.readTimeout = readTimeoutMs
        connection.setRequestProperty("Accept", "application/json")
        connection.setRequestProperty("User-Agent", "Mozilla/5.0 AyyarSmartTrader/1.0")
        try {
            if (connection.responseCode !in 200..299)
                throw IllegalStateException("TSETMC HTTP " + connection.responseCode)
            return JSONObject(connection.inputStream.bufferedReader().use { it.readText() })
        } finally { connection.disconnect() }
    }

    val searchConnection = URL(base + "Instrument/GetInstrumentSearch/" +
        java.net.URLEncoder.encode("عیار", "UTF-8")).openConnection() as HttpURLConnection
    searchConnection.requestMethod = "GET"
    searchConnection.connectTimeout = 5000
    searchConnection.readTimeout = 7000
    searchConnection.setRequestProperty("Accept", "application/json")
    searchConnection.setRequestProperty("User-Agent", "Mozilla/5.0 AyyarSmartTrader/1.0")
    val searchPayload = try {
        if (searchConnection.responseCode !in 200..299)
            throw IllegalStateException("TSETMC search HTTP " + searchConnection.responseCode)
        org.json.JSONTokener(searchConnection.inputStream.bufferedReader().use { it.readText() }).nextValue()
    } finally { searchConnection.disconnect() }

    val insCode = AyarTsetmcParser.findAyarInstrument(searchPayload)
    val zone = ZoneId.of("Asia/Tehran")
    val live = runCatching {
        val quotePayload = getJson("ClosingPrice/GetClosingPriceInfo/" + insCode)
        val quoteBody = quotePayload.optJSONObject("closingPriceInfo")
            ?: throw IllegalStateException("TSETMC AYAR quote body missing")
        val marketState = quoteBody.optJSONObject("instrumentState")
            ?.optString("cEtavalTitle").orEmpty()
        require(AyarTsetmcParser.isTradableMarketState(marketState)) {
            "TSETMC AYAR market state is unknown or not tradable"
        }
        val parsed = AyarTsetmcParser.parseLiveQuote(quotePayload)
        val instant = parsed.tradedAt.atZone(zone).toInstant()
        val age = java.time.Duration.between(instant, java.time.Instant.now()).seconds
        require(age in 0L..180L) { "TSETMC live AYAR quote is stale or future-dated" }
        AyarQuoteUi(
            "صندوق طلای عیار", String.format(Locale.US, "%,.0f", parsed.price),
            "ریال/واحد", "TSETMC مستقیم از گوشی", "LIVE",
            parsed.tradedAt.format(DateTimeFormatter.ofPattern("yyyy/MM/dd HH:mm:ss")),
            "قیمت آخرین معامله؛ عمر داده $age ثانیه. فقط نمایشی؛ بدون سیگنال و اجرای معامله.",
            "قیمت آخرین معامله"
        )
    }.getOrNull()
    if (live != null) return live

    // When the exchange is closed, show the latest verified daily close as historical,
    // never label it as a live quote or use it for signal generation.
    val today = java.time.LocalDate.now(zone)
    var lastFailure: Throwable? = null
    for (offset in 0L..7L) {
        val date = today.minusDays(offset).format(DateTimeFormatter.BASIC_ISO_DATE)
        val historical = runCatching {
            val parsed = AyarTsetmcParser.parseDailyClose(
                getJson("ClosingPrice/GetClosingPriceDaily/" + insCode + "/" + date, 2000, 2500)
            )
            val instant = parsed.tradedAt.atZone(zone).toInstant()
            val age = java.time.Duration.between(instant, java.time.Instant.now()).seconds
            require(age in 0L..604800L) { "TSETMC daily close is outside the 7-day display window" }
            AyarQuoteUi(
                "صندوق طلای عیار", String.format(Locale.US, "%,.0f", parsed.price),
                "ریال/واحد", "TSETMC آخرین قیمت پایانی", "HISTORICAL",
                parsed.tradedAt.format(DateTimeFormatter.ofPattern("yyyy/MM/dd HH:mm:ss")),
                "این آخرین قیمت پایانی ثبت‌شده است، نه قیمت لحظه‌ای. فقط نمایشی؛ بدون سیگنال و اجرای معامله.",
                "آخرین قیمت پایانی"
            )
        }
        if (historical.isSuccess) return historical.getOrThrow()
        lastFailure = historical.exceptionOrNull()
    }
    throw IllegalStateException(
        "قیمت زنده و آخرین قیمت پایانی عیار دریافت نشد؛ " +
            (lastFailure?.message ?: "پاسخ معتبر از TSETMC موجود نیست")
    )
}
private fun fetchQuotes():List<QuoteUi>{
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/market/quotes").openConnection() as HttpURLConnection
 connection.requestMethod="GET"; connection.connectTimeout=7000; connection.readTimeout=7000
 try { if(connection.responseCode !in 200..299) throw IllegalStateException("HTTP " + connection.responseCode)
   val body=connection.inputStream.bufferedReader().use{it.readText()}; val root=JSONObject(body); val arr=root.getJSONArray("quotes"); val result=mutableListOf<QuoteUi>()
   for(i in 0 until arr.length()){ val o=arr.getJSONObject(i); val p=if(o.isNull("price")) "—" else String.format(Locale.US,"%,.2f",o.getDouble("price")); result.add(QuoteUi(o.optString("symbol"),o.optString("name"),p,o.optString("unit"),o.optString("source"),o.optString("status"),o.optString("timestamp","—"))) }
   return result
 } finally { connection.disconnect() }
}

private fun fetchHistory(symbol:String):HistoryUi{
 val connection=URL(BuildConfig.API_BASE_URL+"/v1/market/history?symbol="+symbol).openConnection() as HttpURLConnection
 connection.requestMethod="GET"; connection.connectTimeout=10000; connection.readTimeout=15000
 try {
   if(connection.responseCode !in 200..299) throw IllegalStateException("History HTTP "+connection.responseCode)
   val root=JSONObject(connection.inputStream.bufferedReader().use{it.readText()})
   val series=root.optJSONObject("series") ?: JSONObject()
   val points=mutableListOf<HistoryPoint>()
   collectHistory(series,points)
   val unique=points.filter{it.value>0 && it.value.isFinite()}.distinctBy{it.date}.sortedBy{it.date}
   return HistoryUi(symbol,unique,root.optString("note","میانگین روزانه بازار؛ نه کندل OHLC. منبع: NerkhAra"))
 } finally { connection.disconnect() }
}

private fun collectHistory(value:Any?,out:MutableList<HistoryPoint>){
 when(value){
   is JSONObject -> {
     val dateKeys=listOf("date","day","day_utc","as_of")
     val valueKeys=listOf("price","mean","value","average","daily_mean","close")
     var date:String?=null; var price:Double?=null
     for(k in dateKeys){val v=value.opt(k);if(v is String){date=v;break}}
     for(k in valueKeys){val v=value.opt(k);if(v is Number){price=v.toDouble();break}}
     if(date!=null && price!=null) out.add(HistoryPoint(date!!,price!!))
     val keys=value.keys()
     while(keys.hasNext()){val k=keys.next();val child=value.opt(k)
       if(child is JSONArray || child is JSONObject) collectHistory(child,out)
       else if(date==null && k.matches(Regex("\\d{4}-\\d{2}-\\d{2}")) && child is Number) out.add(HistoryPoint(k,child.toDouble()))
     }
   }
   is JSONArray -> for(i in 0 until value.length()) collectHistory(value.opt(i),out)
 }
}


@Composable private fun IndicatorRow(label:String,value:Double,decimals:Int=2){
 Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
   Text(label,color=muted,fontSize=12.sp)
   Text(String.format(Locale.US,"%."+decimals+"f",value),color=Color.White,fontSize=12.sp,fontWeight=FontWeight.SemiBold)
 }
}

private fun emaValues(values:List<Double>,period:Int):List<Double>{
 if(period<=0 || values.size<period) return emptyList()
 val alpha=2.0/(period+1.0)
 val out=mutableListOf(values.take(period).average())
 for(v in values.drop(period)) out.add(alpha*v+(1-alpha)*out.last())
 return out
}

private fun calculateIndicators(values:List<Double>):IndicatorUi?{
 if(values.size<50 || values.any{!it.isFinite() || it<=0.0}) return null
 val e20=emaValues(values,20).lastOrNull()?:return null
 val e50=emaValues(values,50).lastOrNull()?:return null
 val period=14
 val changes=values.zipWithNext{a,b->b-a}
 var gain=changes.take(period).sumOf{maxOf(it,0.0)}/period
 var loss=changes.take(period).sumOf{maxOf(-it,0.0)}/period
 for(change in changes.drop(period)){
   gain=(gain*(period-1)+maxOf(change,0.0))/period
   loss=(loss*(period-1)+maxOf(-change,0.0))/period
 }
 val rsi=when { loss==0.0 && gain>0.0 -> 100.0; loss==0.0 -> 50.0; else -> 100.0-100.0/(1.0+gain/loss) }
 val fast=emaValues(values,12); val slow=emaValues(values,26)
 if(fast.size<slow.size) return null
 val macdLine=fast.drop(fast.size-slow.size).zip(slow){a,b->a-b}
 val signalLine=emaValues(macdLine,9)
 if(signalLine.isEmpty()) return null
 val macd=macdLine.last(); val signal=signalLine.last()
 return IndicatorUi(e20,e50,rsi,macd,signal,macd-signal)
}


private fun securePaperPrefs(context:Context)=run {
 val master=MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
 EncryptedSharedPreferences.create(context,"ayyar_paper_account_secure",master,
  EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
  EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM)
}

private fun paperApi(method:String,path:String,token:String?=null,body:JSONObject?=null):JSONObject {
 val accountCollectionPath="/v1/paper/accounts"
 val safeAccountPath=Regex(
  "^/v1/paper/accounts/[a-f0-9]{32}(?:/(?:trades(?:/[a-f0-9]{32}/close)?|monitor|notifications|report/daily|report/performance\\?period=(?:week|month)|analytics/strategy|integrity))?$"
 )
 val isCreateAccount=path==accountCollectionPath && method=="POST"
 require(isCreateAccount || path.matches(safeAccountPath)) { "مسیر درخواست حساب آزمایشی معتبر نیست." }
 require(method in setOf("GET","POST")) { "روش درخواست حساب آزمایشی مجاز نیست." }
 val baseUrl=URL(BuildConfig.API_BASE_URL)
 require(baseUrl.protocol=="https" && baseUrl.host=="ayyar-smart-trader-api.ayyar-smart-trader.workers.dev" && baseUrl.path.trimEnd('/').isEmpty()) {
  "نشانی امن سرور عیار معتبر نیست."
 }
 val connection=URL(baseUrl.toString().trimEnd('/')+path).openConnection() as HttpURLConnection
 connection.requestMethod=method
 connection.connectTimeout=10000
 connection.readTimeout=15000
 connection.setRequestProperty("Accept","application/json")
 if(!token.isNullOrBlank()) connection.setRequestProperty("Authorization","Bearer "+token)
 try {
  if(body!=null) {
   connection.doOutput=true
   connection.setRequestProperty("Content-Type","application/json")
   connection.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
  }
  val code=connection.responseCode
  val stream=if(code in 200..299) connection.inputStream else connection.errorStream
  val responseText=stream?.bufferedReader()?.use { it.readText() }.orEmpty()
  val result=runCatching { if(responseText.isBlank()) JSONObject() else JSONObject(responseText) }.getOrElse {
   if(code !in 200..299) throw IllegalStateException("خطای سرور (HTTP $code)")
   throw IllegalStateException("پاسخ سرور معتبر نیست.")
  }
  if(code !in 200..299) {
   val message=result.optString("error").ifBlank { result.optString("message") }.ifBlank { "خطای سرور (HTTP $code)" }
   throw IllegalStateException(message)
  }
  return result
 } finally {
  connection.disconnect()
 }
}

@Composable private fun PaperAccountCard(currentSignal:SignalUi?){
 val context=LocalContext.current
 val prefs=remember{runCatching{securePaperPrefs(context)}.getOrNull()}
 var accountId by remember{mutableStateOf(prefs?.getString("account_id","")?:"")}
 var token by remember{mutableStateOf(prefs?.getString("access_token","")?:"")}
 var capital by remember{mutableStateOf("10000")}
 var currency by remember{mutableStateOf("USD")}
 var symbol by remember{mutableStateOf("XAUUSD")}
 var side by remember{mutableStateOf("BUY")}
 var quantity by remember{mutableStateOf("0.01")}
 var entry by remember{mutableStateOf("")}
 var stop by remember{mutableStateOf("")}
 var target by remember{mutableStateOf("")}
 var strategyId by remember{mutableStateOf("MANUAL")}
 var signalId by remember{mutableStateOf("")}
 var exitPrice by remember{mutableStateOf("")}
 var summary by remember{mutableStateOf<JSONObject?>(null)}
 var trades by remember{mutableStateOf<JSONArray?>(null)}
 var status by remember{mutableStateOf(if(prefs==null) "ذخیره‌سازی رمزگذاری‌شده دستگاه در دسترس نیست." else "حساب آزمایشی ایجاد نشده است.")}
 var busy by remember{mutableStateOf(false)}
 val scope= rememberCoroutineScope()

 fun reload(){
  if(accountId.isBlank()||token.isBlank()) return
  scope.launch{
   busy=true
   try{
    val result=withContext(Dispatchers.IO){
     val s=paperApi("GET","/v1/paper/accounts/$accountId",token)
     val t=paperApi("GET","/v1/paper/accounts/$accountId/trades",token)
     Pair(s,t.optJSONArray("trades")?:JSONArray())
    }
    summary=result.first;trades=result.second;status="حساب آزمایشی همگام شد."
   }catch(e:Exception){status=e.message?:"خطا در دریافت حساب آزمایشی."}
   finally{busy=false}
  }
 }

 LaunchedEffect(accountId,token){
  if(accountId.isNotBlank()&&token.isNotBlank()){
   try{
    val result=withContext(Dispatchers.IO){
     val s=paperApi("GET","/v1/paper/accounts/$accountId",token)
     val t=paperApi("GET","/v1/paper/accounts/$accountId/trades",token)
     Pair(s,t.optJSONArray("trades")?:JSONArray())
    }
    summary=result.first;trades=result.second;status="حساب آزمایشی بازیابی شد."
   }catch(e:Exception){status=e.message?:"بازیابی حساب ناموفق بود."}
  }
 }

 Card(colors=CardDefaults.cardColors(containerColor=panel),shape=RoundedCornerShape(18.dp)){
  Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(9.dp)){
   Text("حساب آزمایشی پایدار",color=gold,fontSize=18.sp,fontWeight=FontWeight.Bold)
   Text("ذخیره روی Cloudflare SQLite • بدون اتصال به بروکر • بدون سفارش واقعی",color=muted,fontSize=11.sp)
   if(accountId.isBlank()){
    OutlinedTextField(value=capital,onValueChange={capital=it},label={Text("سرمایه اولیه مجازی")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
     FilterChip(selected=currency=="USD",onClick={currency="USD"},label={Text("USD")})
     FilterChip(selected=currency=="IRT",onClick={currency="IRT"},label={Text("تومان")})
    }
    Button(enabled=!busy&&prefs!=null&&capital.toDoubleOrNull()?.let{it>0.0}==true,onClick={
     scope.launch{
      busy=true
      try{
       val created=withContext(Dispatchers.IO){paperApi("POST","/v1/paper/accounts",body=JSONObject().put("starting_capital",capital.toDouble()).put("currency",currency))}
       val id=created.getString("account_id");val access=created.getString("access_token")
       withContext(Dispatchers.IO){prefs?.edit()?.putString("account_id",id)?.putString("access_token",access)?.apply()}
       accountId=id;token=access;status="حساب ساخته شد؛ توکن در حافظه رمزگذاری‌شده دستگاه ذخیره شد."
      }catch(e:Exception){status=e.message?:"ساخت حساب ناموفق بود."}
      finally{busy=false}
     }
    },modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text(if(busy)"در حال ایجاد…" else "ایجاد حساب آزمایشی")}
   }else{
    Text("شناسه حساب: "+accountId,color=muted,fontSize=10.sp)
    summary?.let{s->
     Text("موجودی: "+String.format(Locale.US,"%,.2f",s.optDouble("balance"))+" "+s.optString("currency"),color=Color.White,fontSize=22.sp,fontWeight=FontWeight.Bold)
     Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
      Text("سود/زیان تحقق‌یافته",color=muted,fontSize=11.sp)
      Text(String.format(Locale.US,"%,.2f",s.optDouble("realized_pnl")),color=if(s.optDouble("realized_pnl")>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=12.sp)
     }
     Text("معاملات باز: ${s.optInt("open_trades")} • بسته: ${s.optInt("closed_trades")}",color=muted,fontSize=11.sp)
    }
    OutlinedButton(onClick={reload()},enabled=!busy,modifier=Modifier.fillMaxWidth()){Text("به‌روزرسانی حساب و دفتر معاملات")}
    OutlinedButton(enabled=!busy,onClick={
     scope.launch{
      busy=true
      try{
       val result=withContext(Dispatchers.IO){
        paperApi("POST","/v1/paper/accounts/$accountId/monitor",token,JSONObject())
       }
       val closed=result.optInt("closed")
       status="پایش کندل ۱۵ دقیقه‌ای XAUS انجام شد؛ $closed معامله با حد ضرر/سود بسته شد."
       val refreshed=withContext(Dispatchers.IO){
        val s=paperApi("GET","/v1/paper/accounts/$accountId",token)
        val t=paperApi("GET","/v1/paper/accounts/$accountId/trades",token)
        Pair(s,t.optJSONArray("trades")?:JSONArray())
       }
       summary=refreshed.first;trades=refreshed.second
      }catch(e:Exception){status=e.message?:"داده بازار در دسترس نیست؛ هیچ معامله‌ای بسته نشد."}
      finally{busy=false}
     }
    },modifier=Modifier.fillMaxWidth()){Text("پایش حد ضرر و حد سود با کندل زنده")}
    Text("این دکمه آخرین کندل کامل ۱۵ دقیقه‌ای XAU/USD را بررسی می‌کند؛ پایش خودکار سرور هر ۵ دقیقه فعال است؛ بستن معامله بر اساس کندل کامل ۱۵ دقیقه‌ای ممکن است تا بسته‌شدن کندل تأخیر داشته باشد.",color=muted,fontSize=10.sp)
    Divider(color=Color(0xFF303746))
    Text("ثبت موقعیت فرضی",color=gold,fontWeight=FontWeight.SemiBold)
    val usableSignal=currentSignal?.takeIf{it.signalId.isNotBlank()&&it.status=="LIVE"&&it.qualityStatus=="PASSED"&&it.signal in listOf("BUY","SELL")&&it.entry.toDoubleOrNull()?.let{v->v>0}==true&&it.stop.toDoubleOrNull()?.let{v->v>0}==true&&it.target.toDoubleOrNull()?.let{v->v>0}==true}
    if(usableSignal!=null){
     Text("سیگنال معتبر فعلی • ${if(usableSignal.signal=="BUY")"خرید" else "فروش"} • شناسه آماده اتصال",color=Color(0xFF8FD6A8),fontSize=11.sp,fontWeight=FontWeight.SemiBold)
     OutlinedButton(enabled=!busy,onClick={
      symbol="XAUUSD";side=usableSignal.signal
      entry=usableSignal.entry;stop=usableSignal.stop;target=usableSignal.target
      strategyId="MTF_XAU";signalId=usableSignal.signalId
      status="پارامترهای سیگنال فعلی در فرم آزمایشی قرار گرفت؛ پیش از ثبت، حجم و قیمت‌ها را بررسی کن."
     },modifier=Modifier.fillMaxWidth()){Text("استفاده از سیگنال فعلی")}
    }else{
     Text("سیگنال زنده و تأییدشده برای اتصال به فرم موجود نیست؛ ثبت دستی همچنان ممکن است.",color=muted,fontSize=10.sp)
    }
    OutlinedTextField(value=symbol,onValueChange={symbol=it.uppercase(Locale.US)},label={Text("نماد (مثلاً XAUUSD)")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
     FilterChip(selected=side=="BUY",onClick={side="BUY"},label={Text("خرید")})
     FilterChip(selected=side=="SELL",onClick={side="SELL"},label={Text("فروش")})
    }
    OutlinedTextField(value=quantity,onValueChange={quantity=it},label={Text("حجم")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    OutlinedButton(
     enabled=!busy&&summary?.optDouble("balance",0.0)?.let{it>0}==true&&entry.toDoubleOrNull()?.let{it>0&&it.isFinite()}==true&&stop.toDoubleOrNull()?.let{it>0&&it.isFinite()}==true&&
      (if(side=="BUY") (stop.toDoubleOrNull()?:0.0)<(entry.toDoubleOrNull()?:0.0) else (stop.toDoubleOrNull()?:0.0)>(entry.toDoubleOrNull()?:0.0)),
     onClick={
      val available=summary?.optDouble("balance",0.0)?:0.0
      val entryValue=entry.toDoubleOrNull()?:0.0
      val stopValue=stop.toDoubleOrNull()?:0.0
      val perUnitRisk=kotlin.math.abs(entryValue-stopValue)+(entryValue+stopValue)*0.0005
      val riskBudget=available*0.01
      val riskSized=if(perUnitRisk>0&&perUnitRisk.isFinite()) riskBudget/perUnitRisk else 0.0
      val balanceSized=available/(entryValue*1.0005)
      val raw=minOf(riskSized,balanceSized)
      val sized=kotlin.math.floor(raw*1_000_000.0)/1_000_000.0
      if(sized>0&&sized.isFinite()){
       quantity=String.format(Locale.US,"%.6f",sized).trimEnd('0').trimEnd('.')
       status="حجم بر اساس سقف ریسک ۱٪ و موجودی آزاد محاسبه شد؛ مقدار نهایی را بررسی کن."
      }else{
       status="با موجودی و فاصله حد ضرر فعلی، حجم قابل‌قبول محاسبه نشد."
      }
     },modifier=Modifier.fillMaxWidth()
    ){Text("محاسبه خودکار حجم با ریسک ۱٪")}
    OutlinedTextField(value=entry,onValueChange={entry=it},label={Text("قیمت ورود")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    OutlinedTextField(value=stop,onValueChange={stop=it},label={Text("حد ضرر")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    OutlinedTextField(value=target,onValueChange={target=it},label={Text("حد سود")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    OutlinedTextField(value=strategyId,onValueChange={strategyId=it},label={Text("شناسه استراتژی (مثلاً EMA20_50)")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    OutlinedTextField(value=signalId,onValueChange={signalId=it},label={Text("شناسه سیگنال معتبر (حداکثر ۶۰ دقیقه)")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    val q=quantity.toDoubleOrNull()
    val e=entry.toDoubleOrNull()
    val sl=stop.toDoubleOrNull()
    val tp=target.toDoubleOrNull()
    val balance=summary?.optDouble("balance")?:0.0
    val directional=q!=null&&e!=null&&sl!=null&&tp!=null&&
      q.isFinite()&&e.isFinite()&&sl.isFinite()&&tp.isFinite()&&q>0&&e>0&&sl>0&&tp>0&&
      (if(side=="BUY") sl<e&&tp>e else sl>e&&tp<e)
    val estimatedFees=if(directional) q!!*(e!!+sl!!)*0.0005 else 0.0
    val estimatedRisk=if(directional) q!!*kotlin.math.abs(e!!-sl!!)+estimatedFees else 0.0
    val riskPercent=if(balance>0) estimatedRisk/balance*100 else Double.POSITIVE_INFINITY
    val reward=if(directional) q!!*kotlin.math.abs(tp!!-e!!) else 0.0
    val rewardRisk=if(estimatedRisk>0) reward/estimatedRisk else 0.0
    val valid=directional&&balance>0&&estimatedRisk.isFinite()&&estimatedRisk>0&&estimatedRisk<=balance*0.01+1e-8
    if(directional){
     Text("ریسک برآوردی با کارمزد: ${String.format(Locale.US,"%.2f",estimatedRisk)} • ${String.format(Locale.US,"%.2f",riskPercent)}٪ موجودی",color=if(valid) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=11.sp,fontWeight=FontWeight.SemiBold)
     Text("نسبت سود بالقوه به ریسک: ${String.format(Locale.US,"%.2f",rewardRisk)} • سقف ریسک هر معامله: ۱٪",color=muted,fontSize=10.sp)
    }else{
     Text("چیدمان قیمت نامعتبر است: برای خرید حد ضرر باید پایین‌تر و هدف بالاتر از ورود باشد؛ برای فروش برعکس.",color=Color(0xFFFF8D8D),fontSize=10.sp)
    }
    if(directional&&balance>0&&estimatedRisk>balance*0.01)
     Text("ریسک این موقعیت از سقف ۱٪ موجودی بیشتر است؛ حجم یا فاصله حد ضرر را کاهش بده.",color=Color(0xFFFF8D8D),fontSize=10.sp)
    Button(enabled=!busy&&valid,onClick={
     scope.launch{
      busy=true
      try{
       withContext(Dispatchers.IO){paperApi("POST","/v1/paper/accounts/$accountId/trades",token,
        JSONObject().put("symbol",symbol.trim()).put("side",side).put("quantity",quantity.toDouble())
         .put("entry_price",entry.toDouble()).put("stop_loss",stop.toDouble()).put("take_profit",target.toDouble())
         .put("idempotency_key",java.util.UUID.randomUUID().toString())
         .put("strategy_id",strategyId.trim().ifBlank{"MANUAL"})
         .apply{if(signalId.isNotBlank()){put("signal_id",signalId.trim()).put("signal_type",side)}})}
       status="موقعیت آزمایشی ثبت شد و به استراتژی ${strategyId.trim().ifBlank{"MANUAL"}} منتسب شد."
       val result=withContext(Dispatchers.IO){
        val s=paperApi("GET","/v1/paper/accounts/$accountId",token)
        val t=paperApi("GET","/v1/paper/accounts/$accountId/trades",token)
        Pair(s,t.optJSONArray("trades")?:JSONArray())
       }
       summary=result.first;trades=result.second
      }catch(e:Exception){status=e.message?:"ثبت موقعیت ناموفق بود."}
      finally{busy=false}
     }
    },modifier=Modifier.fillMaxWidth(),colors=ButtonDefaults.buttonColors(containerColor=gold,contentColor=bg)){Text("ثبت معامله آزمایشی")}
    Text("ریسک هر موقعیت حداکثر ۱٪ موجودی است؛ قیمت‌ها را فقط از داده معتبر بازار وارد کن.",color=muted,fontSize=10.sp)
    OutlinedTextField(value=exitPrice,onValueChange={exitPrice=it},label={Text("قیمت خروج برای بستن موقعیت")},modifier=Modifier.fillMaxWidth(),singleLine=true)
    Text("دفتر معاملات",color=gold,fontWeight=FontWeight.SemiBold)
    val rows=trades
    if(rows==null||rows.length()==0) Text("هنوز معامله‌ای ثبت نشده است.",color=muted,fontSize=11.sp)
    else for(i in 0 until rows.length()){
     val trade=rows.optJSONObject(i)?:continue
     Column(Modifier.fillMaxWidth().padding(vertical=4.dp),verticalArrangement=Arrangement.spacedBy(3.dp)){
      Text("${trade.optString("symbol")} • ${if(trade.optString("side")=="BUY")"خرید" else "فروش"} • ${trade.optString("status")}",color=Color.White,fontWeight=FontWeight.SemiBold,fontSize=12.sp)
      Text("حجم ${trade.optDouble("quantity")} • ورود ${trade.optDouble("entry_price")} • حدضرر ${trade.optDouble("stop_loss")} • هدف ${trade.optDouble("take_profit")}",color=muted,fontSize=10.sp)
      if(trade.optString("status")=="OPEN"){
       OutlinedButton(enabled=!busy&&exitPrice.toDoubleOrNull()?.let{it>0}==true,onClick={
        scope.launch{
         busy=true
         try{
          withContext(Dispatchers.IO){paperApi("POST","/v1/paper/accounts/$accountId/trades/${trade.getString("trade_id")}/close",token,JSONObject().put("exit_price",exitPrice.toDouble()))}
          val result=withContext(Dispatchers.IO){
           val s=paperApi("GET","/v1/paper/accounts/$accountId",token)
           val t=paperApi("GET","/v1/paper/accounts/$accountId/trades",token)
           Pair(s,t.optJSONArray("trades")?:JSONArray())
          }
          summary=result.first;trades=result.second;status="معامله آزمایشی بسته شد."
         }catch(e:Exception){status=e.message?:"بستن معامله ناموفق بود."}
         finally{busy=false}
        }
       },modifier=Modifier.fillMaxWidth()){Text("بستن با قیمت واردشده")}
      }else{
       Text("سود/زیان تحقق‌یافته: "+String.format(Locale.US,"%.2f",trade.optDouble("realized_pnl")),color=muted,fontSize=10.sp)
      }
     }
     Divider(color=Color(0xFF303746))
    }
   }
   if(accountId.isNotBlank()) PaperActivityCard(accountId,token)
   Text(status,color=if(status.contains("ناموفق")||status.contains("خطا")||status.contains("حد")||status.contains("موجودی")) Color(0xFFFFB86B) else muted,fontSize=11.sp)
  }
 }
}

@Composable private fun PaperActivityCard(accountId:String,token:String){
 var refresh by remember{mutableIntStateOf(0)}
 var report by remember{mutableStateOf<JSONObject?>(null)}
 var performance by remember{mutableStateOf<JSONObject?>(null)}
 var period by remember{mutableStateOf("week")}
 var notifications by remember{mutableStateOf<JSONArray?>(null)}
 var strategyAnalytics by remember{mutableStateOf<JSONObject?>(null)}
 var loading by remember{mutableStateOf(false)}
 var error by remember{mutableStateOf("")}
 val scope=rememberCoroutineScope()
 fun load(){
  scope.launch{
   loading=true;error=""
   try{
    val result=withContext(Dispatchers.IO){
     val day=paperApi("GET","/v1/paper/accounts/$accountId/report/daily",token)
     val stats=paperApi("GET","/v1/paper/accounts/$accountId/report/performance?period=$period",token)
     val events=paperApi("GET","/v1/paper/accounts/$accountId/notifications",token)
     val attribution=paperApi("GET","/v1/paper/accounts/$accountId/analytics/strategy",token)
     arrayOf(day,stats,JSONObject().put("notifications",events.optJSONArray("notifications")?:JSONArray()),attribution)
    }
    report=result[0];performance=result[1];notifications=result[2].optJSONArray("notifications");strategyAnalytics=result[3]
   }catch(e:Exception){error=e.message?:"دریافت گزارش و اعلان‌ها ناموفق بود."}
   finally{loading=false}
  }
 }
 LaunchedEffect(accountId,token,refresh,period){if(accountId.isNotBlank()&&token.isNotBlank()) load()}
 Card(colors=CardDefaults.cardColors(containerColor=Color(0xFF151C28)),shape=RoundedCornerShape(14.dp)){
  Column(Modifier.fillMaxWidth().padding(12.dp),verticalArrangement=Arrangement.spacedBy(7.dp)){
   Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){
    Text("گزارش روزانه و اعلان‌ها",color=gold,fontWeight=FontWeight.SemiBold,fontSize=14.sp)
    TextButton(onClick={refresh++},enabled=!loading){Text(if(loading)"در حال دریافت…" else "بروزرسانی")}
   }
   report?.let{r->
    Text("امروز (UTC) • معاملات بسته‌شده: ${r.optInt("closed_trades")}",color=Color.White,fontSize=12.sp)
    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
     Text("برد: ${r.optInt("wins")} • باخت: ${r.optInt("losses")}",color=muted,fontSize=11.sp)
     val pnl=r.optDouble("realized_pnl")
     Text("سود/زیان: ${String.format(Locale.US,"%.2f",pnl)}",color=if(pnl>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D),fontSize=12.sp,fontWeight=FontWeight.SemiBold)
    }
    Text("کارمزد ثبت‌شده: ${String.format(Locale.US,"%.2f",r.optDouble("fees"))} • منطقه زمانی UTC",color=muted,fontSize=10.sp)
   }
   Divider(color=Color(0xFF303746))
   Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){
    Text("عملکرد معاملات",color=Color.White,fontSize=12.sp,fontWeight=FontWeight.SemiBold)
    Row(horizontalArrangement=Arrangement.spacedBy(4.dp)){
     TextButton(onClick={period="week"},enabled=period!="week"){Text("۷ روز")}
     TextButton(onClick={period="month"},enabled=period!="month"){Text("۳۰ روز")}
    }
   }
   performance?.let{p->
    val pnl=p.optDouble("net_pnl")
    val pnlColor=if(pnl>=0) Color(0xFF8FD6A8) else Color(0xFFFF8D8D)
    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
     Column { Text("بازده خالص",color=muted,fontSize=10.sp);Text(String.format(Locale.US,"%.2f",pnl),color=pnlColor,fontSize=15.sp,fontWeight=FontWeight.Bold) }
     Column { Text("درصد برد",color=muted,fontSize=10.sp);Text(String.format(Locale.US,"%.1f%%",p.optDouble("win_rate_pct")),color=Color.White,fontSize=14.sp,fontWeight=FontWeight.SemiBold) }
     Column { Text("افت سرمایه",color=muted,fontSize=10.sp);Text(String.format(Locale.US,"%.2f%%",p.optDouble("max_drawdown_pct")),color=Color(0xFFFFB86B),fontSize=14.sp,fontWeight=FontWeight.SemiBold) }
    }
    val pf=if(p.isNull("profit_factor"))"—" else String.format(Locale.US,"%.2f",p.optDouble("profit_factor"))
    Text("معاملات: ${p.optInt("closed_trades")} • ضریب سود: $pf • امید ریاضی: ${String.format(Locale.US,"%.2f",p.optDouble("expectancy"))}",color=muted,fontSize=10.sp)
    Text("بیشترین افت: ${String.format(Locale.US,"%.2f",p.optDouble("max_drawdown"))} • کارمزد: ${String.format(Locale.US,"%.2f",p.optDouble("fees"))}",color=muted,fontSize=10.sp)
    val curve=p.optJSONArray("equity_curve")?:JSONArray()
    if(curve.length()>0){
     val maxAbs=(0 until curve.length()).maxOfOrNull{curve.optJSONObject(it)?.optDouble("daily_pnl")?.let{kotlin.math.abs(it)}?:0.0}?:0.0
     Row(Modifier.fillMaxWidth().height(48.dp),horizontalArrangement=Arrangement.spacedBy(3.dp),verticalAlignment=Alignment.Bottom){
      for(i in 0 until curve.length()){
       val point=curve.optJSONObject(i)?:continue
       val daily=point.optDouble("daily_pnl")
       val barHeight=if(maxAbs>0)(4.0+34.0*kotlin.math.abs(daily)/maxAbs).dp else 4.dp
       Box(Modifier.weight(1f).height(barHeight).background(if(daily>=0)Color(0xFF4D9B72) else Color(0xFFB75E5E),RoundedCornerShape(topStart=3.dp,topEnd=3.dp)))
      }
     }
     Text("نمودار تغییرات روزانه سود/زیان • ${p.optString("start_date")} تا ${p.optString("end_date")} (UTC)",color=muted,fontSize=9.sp)
    }
    Text("افت سرمایه بر اساس موجودی تحقق‌یافته روزانه محاسبه شده؛ سود/زیان باز و نوسان درون‌روزی در آن لحاظ نشده است.",color=muted,fontSize=9.sp)
   }
   Divider(color=Color(0xFF303746))
   Text("تحلیل عملکرد استراتژی‌ها",color=Color.White,fontSize=12.sp,fontWeight=FontWeight.SemiBold)
   strategyAnalytics?.let{analytics->
    Text("معاملات بسته‌شده: ${analytics.optInt("total_closed_trades")} • دارای شناسه استراتژی: ${analytics.optInt("attributed_closed_trades")} • بدون انتساب: ${analytics.optInt("unattributed_closed_trades")}",color=muted,fontSize=10.sp)
    val groups=analytics.optJSONArray("groups")?:JSONArray()
    if(groups.length()==0) Text("برای تحلیل، معاملات آزمایشی را با شناسه استراتژی و سیگنال ثبت کن.",color=muted,fontSize=10.sp)
    else for(i in 0 until minOf(groups.length(),8)){
     val group=groups.optJSONObject(i)?:continue
     val label=group.optString("strategy_id","UNATTRIBUTED")
     val signal=group.optString("signal_type","UNATTRIBUTED")
     val guidance=group.optString("risk_guidance","NO_AUTOMATIC_CHANGE")
     Column(verticalArrangement=Arrangement.spacedBy(2.dp)){
      Text("$label • $signal",color=gold,fontSize=11.sp,fontWeight=FontWeight.SemiBold)
      Text("تعداد: ${group.optInt("closed_trades")} • برد: ${String.format(Locale.US,"%.1f%%",group.optDouble("win_rate_pct"))} • خالص: ${String.format(Locale.US,"%.2f",group.optDouble("net_pnl"))}",color=muted,fontSize=10.sp)
      Text("امید ریاضی: ${String.format(Locale.US,"%.2f",group.optDouble("expectancy"))} • وضعیت نمونه: ${if(group.optString("sample_quality")=="MINIMUM_SAMPLE_MET")"حداقل نمونه تأمین شده" else "نمونه ناکافی"}",color=muted,fontSize=9.sp)
      if(guidance=="CONSIDER_HALF_RISK") Text("پیشنهاد احتیاطی: بررسی کاهش ریسک به نصف",color=Color(0xFFFFB86B),fontSize=10.sp)
     }
     if(i<minOf(groups.length(),8)-1) Divider(color=Color(0xFF303746))
    }
    Text("این تحلیل فقط معاملات دارای داده واقعی را گروه‌بندی می‌کند. پیشنهاد ریسک صرفاً راهنماست؛ ریسک خودکار تغییر نمی‌کند و هرگز افزایش نمی‌یابد.",color=muted,fontSize=9.sp)
   }
   Divider(color=Color(0xFF303746))
   Text("آخرین اعلان‌های بسته‌شدن",color=Color.White,fontSize=12.sp,fontWeight=FontWeight.SemiBold)
   val items=notifications
   if(items==null||items.length()==0) Text("هنوز اعلانی ثبت نشده است.",color=muted,fontSize=11.sp)
   else for(i in 0 until minOf(items.length(),8)){
    val event=items.optJSONObject(i)?:continue
    val pnl=event.optDouble("realized_pnl")
    Column(verticalArrangement=Arrangement.spacedBy(2.dp)){
     Text(event.optString("title","معامله بسته شد"),color=Color.White,fontSize=11.sp,fontWeight=FontWeight.SemiBold)
     Text(event.optString("message"),color=muted,fontSize=10.sp)
     Text(formatLocalTimestamp(event.optString("created_at")),color=muted,fontSize=9.sp)
    }
    if(i<minOf(items.length(),8)-1) Divider(color=Color(0xFF303746))
   }
   if(error.isNotBlank()) Text(error,color=Color(0xFFFFB86B),fontSize=10.sp)
   Text("اعلان‌ها داخل برنامه ذخیره می‌شوند؛ اعلان پوش‌نوتیفیکیشن سیستم‌عامل هنوز فعال نیست.",color=muted,fontSize=9.sp)
  }
 }
}


/**
 * Minimal signal-first home. The existing signal eligibility checks remain the
 * single authority: unverified BUY/SELL responses are rendered as NO_TRADE.
 * This screen intentionally contains no order-placement controls.
 */
@Composable
fun AyyarSimpleHome() {
    var refresh by remember { mutableIntStateOf(0) }
    var ayar by remember { mutableStateOf<Result<AyarQuoteUi>?>(null) }
    var ayarNav by remember { mutableStateOf<AyarNavUi?>(null) }
    var gold18 by remember { mutableStateOf<Result<QuoteUi>?>(null) }

    // Load the three independent sources concurrently so a slow AYAR/TSETMC
    // request cannot delay the reference 18K gold price or NAV status.
    LaunchedEffect(refresh) {
        ayar = runCatching { withContext(Dispatchers.IO) { fetchAyarQuote() } }
    }
    LaunchedEffect(refresh) {
        ayarNav = runCatching { withContext(Dispatchers.IO) { fetchAyarNavStatus() } }
            .getOrElse { AyarNavUi.unavailable() }
    }
    LaunchedEffect(refresh) {
        gold18 = runCatching { withContext(Dispatchers.IO) {
            fetchQuotes().firstOrNull { it.symbol == "GOLD18" }
                ?: throw IllegalStateException("قیمت مرجع طلای ۱۸ عیار موجود نیست")
        } }
    }
    LaunchedEffect(Unit) {
        while (true) {
            delay(60_000)
            refresh++
        }
    }

    val ayarValue = ayar?.getOrNull()
    val ayarFresh = ayarValue?.status == "LIVE" && ayarValue.price != "—"

    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = gold, background = bg, surface = panel,
            onPrimary = bg, onBackground = Color.White, onSurface = Color.White
        )
    ) {
        Scaffold(
            containerColor = bg,
            topBar = {
                Row(
                    Modifier.fillMaxWidth().background(bg).padding(horizontal = 22.dp, vertical = 18.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    Box(Modifier.size(44.dp).background(gold, RoundedCornerShape(14.dp)), contentAlignment = Alignment.Center) {
                        Text("A", color = bg, fontSize = 27.sp, fontWeight = FontWeight.Black)
                    }
                    Column(Modifier.weight(1f)) {
                        Text("عیار هوشمند", color = Color.White, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                        Text("صندوق طلای عیار • بازار ایران", color = gold, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                    }
                    Text("●", color = if (ayarFresh) Color(0xFF35C98A) else Color(0xFFFFB86B), fontSize = 12.sp)
                }
            }
        ) { padding ->
            LazyColumn(
                Modifier.fillMaxSize().padding(padding).padding(horizontal = 18.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
                contentPadding = PaddingValues(bottom = 28.dp)
            ) {
                item {
                    Text("مبنای تحلیل و سیگنال", color = muted, fontSize = 13.sp)
                    Spacer(Modifier.height(5.dp))
                    Text("صندوق طلای عیار (نماد عیار)", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                    Text("این نماد از طریق کارگزاری و سامانه معاملاتی بورس قابل معامله است؛ قیمت هر واحد با قیمت هر گرم طلای ۱۸ عیار یکسان نیست.", color = muted, fontSize = 11.sp, lineHeight = 17.sp)
                }
                item {
                    Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(26.dp), colors = CardDefaults.cardColors(containerColor = panel)) {
                        Column(
                            Modifier.fillMaxWidth().padding(22.dp),
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            Text("وضعیت سیگنال عیار", color = muted, fontSize = 13.sp)
                            Text("فعلاً صبر کن", color = gold, fontSize = 32.sp, fontWeight = FontWeight.Black)
                            Text(
                                "قیمت لحظه‌ای صندوق به‌تنهایی برای صدور سیگنال کافی نیست. تا اعتبارسنجی تاریخچه و کندل‌های معاملاتی خود نماد عیار، خرید و فروش صادر نمی‌شود.",
                                color = muted, fontSize = 12.sp, lineHeight = 19.sp
                            )
                        }
                    }
                }
                item {
                    Text("قیمت واحد صندوق عیار", color = gold, fontSize = 15.sp, fontWeight = FontWeight.Bold)
                    Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp), colors = CardDefaults.cardColors(containerColor = panel)) {
                        Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            when {
                                ayar == null -> Text("در حال دریافت قیمت نماد عیار از TSETMC…", color = muted, fontSize = 12.sp)
                                ayar?.isFailure == true -> {
                                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                        Text("اطلاعات نماد عیار فعلاً در دسترس نیست؛ قیمت نمایش داده نمی‌شود.", color = Color(0xFFFFB86B), fontSize = 12.sp)
                                        val failure = ayar?.exceptionOrNull()
                                        if (failure != null) {
                                            Text(
                                                "جزئیات فنی: ${failure.javaClass.simpleName}: ${failure.message ?: "بدون شرح"}",
                                                color = muted, fontSize = 10.sp, lineHeight = 15.sp
                                            )
                                        }
                                    }
                                }
                                ayarValue == null -> Text("پاسخ قیمت نماد عیار نامعتبر است.", color = Color(0xFFFFB86B), fontSize = 12.sp)
                                else -> {
                                    AyyarPriceRow(ayarValue.priceLabel, ayarValue.price + " " + ayarValue.unit)
                                    AyyarPriceRow("وضعیت", if (ayarFresh) "داده زنده و تازه" else if (ayarValue.status == "HISTORICAL") "آخرین قیمت پایانی؛ غیرلحظه‌ای" else "فقط نمایشی؛ غیرقابل معامله")
                                    AyyarPriceRow("منبع", ayarValue.source)
                                    AyyarPriceRow(if (ayarValue.status == "HISTORICAL") "زمان ثبت قیمت پایانی" else "زمان آخرین معامله", formatLocalTimestamp(ayarValue.timestamp))
                                }
                            }
                            AyyarPriceRow("وضعیت NAV", ayarNav?.label ?: "در حال بررسی…")
                            Text(
                                ayarNav?.note ?: "اعتبارسنجی زمان و هویت NAV در حال انجام است.",
                                color = muted, fontSize = 10.sp, lineHeight = 16.sp
                            )
                            Text(
                                "واحد قیمت نمایش‌داده‌شده: ${ayarValue?.unit ?: "نامشخص"}. این عدد قیمت هر گرم طلا نیست و تضمین‌کننده قیمت اجرای سفارش در کارگزاری هم نیست.",
                                color = muted, fontSize = 10.sp, lineHeight = 16.sp
                            )
                        }
                    }
                }
                item {
                    Text("مرجع مقایسه طلای ۱۸ عیار", color = gold, fontSize = 15.sp, fontWeight = FontWeight.Bold)
                    Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp), colors = CardDefaults.cardColors(containerColor = panel)) {
                        Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            when {
                                gold18 == null -> Text("در حال دریافت قیمت مرجع…", color = muted, fontSize = 12.sp)
                                gold18?.isFailure == true -> Text("قیمت مرجع طلای ۱۸ عیار در دسترس نیست.", color = muted, fontSize = 12.sp)
                                else -> {
                                    val q = gold18!!.getOrThrow()
                                    AyyarPriceRow("هر گرم طلای ۱۸ عیار", q.price + " " + q.unit)
                                    AyyarPriceRow("منبع مرجع", q.source)
                                    AyyarPriceRow("زمان ثبت", formatLocalTimestamp(q.timestamp))
                                }
                            }
                            Text("این قیمت فقط برای مقایسه بازار است و وارد محاسبه مستقیم قیمت واحد صندوق نمی‌شود.", color = muted, fontSize = 10.sp)
                        }
                    }
                }
                item {
                    Text("نقاط ورود و خروج", color = gold, fontSize = 15.sp, fontWeight = FontWeight.Bold)
                    Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp), colors = CardDefaults.cardColors(containerColor = panel)) {
                        Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            AyyarPriceRow("نقطه ورود", "—")
                            Divider(color = Color(0xFF303746))
                            AyyarPriceRow("حد سود", "—")
                            Divider(color = Color(0xFF303746))
                            AyyarPriceRow("حد ضرر", "—")
                            Text("تا زمانی که OHLC معتبر خود نماد عیار و هزینه‌های واقعی معامله تأیید نشوند، این مقادیر خالی می‌مانند.", color = muted, fontSize = 11.sp)
                        }
                    }
                }
                item {
                    Button(
                        onClick = { refresh++ },
                        Modifier.fillMaxWidth().height(54.dp),
                        shape = RoundedCornerShape(16.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = gold, contentColor = bg)
                    ) { Text("به‌روزرسانی قیمت عیار", fontSize = 15.sp, fontWeight = FontWeight.Bold) }
                }
                item {
                    Text("اجرای خودکار سفارش غیرفعال است. این نسخه صرفاً داده را نمایش می‌دهد و تا پایان اعتبارسنجی، سیگنال خرید/فروش تولید نمی‌کند.", color = muted, fontSize = 10.sp, lineHeight = 16.sp)
                }
            }
        }
    }
}

@Composable
private fun AyyarPriceRow(label: String, value: String) {
    Row(
        Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(label, color = muted, fontSize = 12.sp)
        Text(value, color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
    }
}
