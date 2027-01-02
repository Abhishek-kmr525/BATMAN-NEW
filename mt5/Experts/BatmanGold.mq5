//+------------------------------------------------------------------+
//| BatmanGold.mq5                                                   |
//| Version 1 EA for XAUUSD on an FTMO-style prop account.           |
//|                                                                  |
//| Purpose of v1: prove the full pipeline works (signals, orders,   |
//| prop-rule guards, data for the portal). It is NOT a tuned        |
//| strategy.                                                        |
//|                                                                  |
//| Entry rules, picked with InpStrategy:                            |
//|   EMA crossover - the default                                    |
//|   Little Rizzy  - strategies/little-rizzy/SPEC.md                |
//|   Gold Scalper  - strategies/gold-scalper/SPEC.md. The only one  |
//|                   that holds several positions (a basket).       |
//|                                                                  |
//| Data written for the portal (MT5 "Common\Files\batman" folder):  |
//|   live/status.json   - live state, refreshed every 2 seconds     |
//|   live/equity.csv    - equity sample every minute                |
//|   live/trades.csv    - one row per closed trade                  |
//|   live/command.txt   - written by the portal (PAUSE/RESUME/      |
//|                        CLOSEALL), read and deleted by the EA     |
//|   live/market.json  - prices for the AI research, every minute   |
//|   live/ai_idea.txt  - an AI trade idea from the portal, read and |
//|                        deleted by the EA. Demo accounts only.    |
//| On a BTC chart the live files go to live-btc/ instead, so the EA |
//| can run on a gold and a BTC chart at once. Pause, trades per day |
//| and closing are per chart; the loss limits count the whole       |
//| account. BTC opens trades on demo accounts only.                 |
//|   results/<run_id>/  - one folder per Strategy Tester run, in    |
//|                        the format of docs/DATA_FORMATS.md        |
//|   progress/<tag>.json - how far a portal backtest is (tester)    |
//|   prices/<symbol>.csv - 15-second prices of a backtest, only     |
//|                        with InpSavePrices, replaced by each run  |
//+------------------------------------------------------------------+
#property copyright "BATMAN-NEW"
#property version   "1.00"
#property description "EMA crossover, Little Rizzy or Gold Scalper entries with prop-firm guards. Writes data for the BATMAN portal."

#include <Trade/Trade.mqh>

//--- Entry rules. The portal sends the number, so never renumber these.
enum ENUM_STRATEGY
  {
   STRAT_EMA   = 0,   // EMA crossover
   STRAT_RIZZY = 1,   // Little Rizzy
   STRAT_SCALP = 2    // Gold Scalper
  };

//--- Strategy
input group "Strategy"
input ENUM_STRATEGY   InpStrategy    = STRAT_EMA;  // Entry rule
input ENUM_TIMEFRAMES InpTF          = PERIOD_CURRENT; // Signal timeframe (Current = chart / tester timeframe)
input int             InpFastEMA     = 20;         // Fast EMA period
input int             InpSlowEMA     = 50;         // Slow EMA period
input int             InpATRPeriod   = 14;         // ATR period
input double          InpSLATRMult   = 1.5;        // Stop-loss = ATR x this
input double          InpRR          = 2.0;        // Take-profit = stop distance x this

//--- Little Rizzy (only used when it is the entry rule)
input group "Little Rizzy"
input int             InpBBPeriod     = 20;        // Bollinger middle line period
input int             InpPivotBars    = 5;         // Bars on each side of a swing high/low
input bool            InpRiskInSwing  = true;      // Skip a trade whose stop is wider than the swing
input bool            InpEarlyExit    = true;      // Take profit early, before the full target
input double          InpEarlyExitPct = 50;        // Early exit at this % of the way to the full target
input bool            InpCustomRR     = false;     // true = full target from the ratio below, false = swing size
input double          InpRizzyRR      = 2.0;       // Full target = stop distance x this (when the ratio is used)

//--- Gold Scalper (only used when it is the entry rule). It also uses the fast/slow EMA (on the
//    trend timeframe), the ATR period, the ATR stop, the max risk % and the max lot (whole basket).
input group "Gold Scalper"
input ENUM_TIMEFRAMES InpScBiasTF     = PERIOD_M5; // Trend timeframe (not shorter than the signal timeframe)
input double          InpScBodyATR    = 0.55;      // Signal candle: body at least ATR x this
input double          InpScRangeATR   = 0.75;      // Signal candle: high-low at least ATR x this
input double          InpScSpreadATR  = 0.12;      // No entry while the spread is above ATR x this
input int             InpScMaxEntries = 8;         // Max entries in one basket
input int             InpScGapSec     = 15;        // Seconds between entries
input double          InpScAddATR     = 0.20;      // Add only after price moved ATR x this in our favour
input double          InpScActivePct  = 50;        // Active capital, % of balance. The rest is never used.
input double          InpScEntryPct   = 1.0;       // Margin per entry, % of active capital
input double          InpScBasketPct  = 8.0;       // Margin of the whole basket, % of active capital
input double          InpScStopPct    = 1.5;       // Basket stop, % of active capital
input double          InpScTargetPct  = 1.0;       // Basket target, % of active capital
input double          InpScTrailPct   = 0.6;       // Protect profit once it reached this % of active capital
input double          InpScGivePct    = 0.3;       // ...and close after giving back this %
input int             InpScMaxMinutes = 30;        // Close the basket after this many minutes (0 = never)
input bool            InpScTrendExit  = true;      // Close the basket when the trend turns against it

//--- Position size
input group "Position size"
input bool            InpUseFixedLot = true;       // true = fixed lot, false = risk % per trade
input double          InpFixedLot    = 0.10;       // Fixed lot (when fixed lot is on)
input double          InpRiskPct     = 0.5;        // Risk % per trade (when fixed lot is off)
input double          InpMaxRiskPct  = 1.0;        // Skip a trade if its stop would lose more than this %
input double          InpMaxLot      = 1.00;       // Hard cap on lot size

//--- EA's own guards (stricter than the prop firm)
input group "EA guards"
input int             InpMaxTradesDay = 3;         // Max new trades per day
input double          InpDailyStopPct = 3.0;       // EA stops for the day at this loss % of initial balance
input double          InpMaxStopPct   = 8.0;       // EA stops completely at this drawdown % of initial balance

//--- Prop firm rules (used for the pass/fail report)
input group "Prop firm rules"
input double          InpInitialBalance = 0;       // Initial account balance (0 = read from account)
input double          InpFirmDailyPct   = 5.0;     // Firm max daily loss %
input double          InpFirmMaxPct     = 10.0;    // Firm max total loss %
input double          InpFirmTargetPct  = 10.0;    // Firm profit target %

//--- Session (broker server time)
input group "Session (server time)"
input int             InpStartHour       = 9;      // Start hour (new trades allowed from)
input int             InpEndHour         = 20;     // End hour (no new trades from)
input int             InpFridayCloseHour = 21;     // Friday: close everything from this hour

//--- System
input group "System"
input long            InpMagic       = 770077;     // Magic number
input string          InpFolder      = "batman";   // Folder inside MT5 Common\Files
input bool            InpSavePrices  = false;      // Backtest only: save its prices for analysis
input string          InpRunTag      = "";         // Backtest tag (set by the portal; leave empty)

//--- Globals
CTrade   trade;
int      hFast = INVALID_HANDLE, hSlow = INVALID_HANDLE, hATR = INVALID_HANDLE, hBasis = INVALID_HANDLE;
bool     isTester   = false;
bool     isBTC      = false;  // this chart is Bitcoin, not gold
ENUM_TIMEFRAMES sigTF = PERIOD_M15; // resolved signal timeframe
double   initBal    = 0;      // initial balance used for % limits
double   dayStartBal = 0;     // balance at start of current server day
int      dayKey     = 0;      // yyyymmdd of current server day
int      tradesToday = 0;
bool     paused     = false;  // set from the portal
bool     dayBlocked = false;  // daily stop reached
bool     hardStop   = false;  // max drawdown stop reached
string   blockReason = "";
string   lastSignal  = "none";
datetime lastBar    = 0;
datetime lastEquityWrite = 0;
ulong    lastCloseTry = 0;    // GetTickCount64 of the last try to close trades after a loss stop
string   logLines[];

//--- Forward declarations
void WriteStatus(const bool stopping);
void WriteBacktest();
void WriteProgress();
void ReadCommand();
void WriteMarket();
void ReadIdea();
void CheckIdea();

//--- AI idea from the portal. It lives in memory only: after a restart it is gone.
string   aiId    = "";        // the last idea received
string   aiState = "";        // waiting, traded or cancelled
string   aiNote  = "";
int      aiDir   = 0;         // +1 buy, -1 sell, 0 = nothing to wait for
int      aiFrom  = 0;         // +1 price has to rise to the entry, -1 it has to fall
double   aiEntry = 0, aiSL = 0, aiTP = 0;
datetime aiExpires = 0;       // GMT
ulong    marketAt  = 0;       // GetTickCount64 of the last market.json

//--- Gold Scalper. The basket itself is read from the open positions, so it survives a restart.
#define SCALP_TAG "Scalper"          // order comment: "Scalper" starts a basket, "Scalper add" adds to it
int      scSignal   = 0;      // direction of the last closed candle's signal, 0 = none
int      scTrend    = 0;      // trend at the last closed candle
double   scATR      = 0;
bool     scReady    = false;  // the last closed candle has been judged
bool     scUsed     = false;  // this signal candle already started a basket
int      scEntries  = 0;      // entries made in the open basket
double   scPeak     = 0;      // best profit of the open basket
string   scClosing  = "";     // why the basket is being closed, until every position is gone
datetime scRetryAt  = 0;      // after a refused order or close: not before this time
string   scSkip     = "";     // last reason for not entering, so it is logged once per candle

//--- Backtest collection (written at the end of the tester run)
string   btTrades[];
string   btEquity[];
double   btPeakEq   = 0;
double   btMaxDDPct = 0;
double   btWorstDayPct = 0;
string   btBreaches = "";
int      btTradeId  = 0;
int      btDays     = 0;
datetime btFirstTime = 0;
ulong    btProgressAt = 0;   // real time of the last progress write, microseconds
bool     btTargetHit = false;
int      btPrices   = INVALID_HANDLE;                    // prices/<symbol>.csv
long     btSlot     = 0;                                 // 15-second slot being collected
double   btO = 0, btH = 0, btL = 0, btC = 0, btSpread = 0; // its bid prices and widest spread

//+------------------------------------------------------------------+
//| Helpers                                                          |
//+------------------------------------------------------------------+
string LiveDir() { return InpFolder + (isBTC ? "\\live-btc" : "\\live"); }
string LivePath(const string name) { return LiveDir() + "\\" + name; }

//--- Terminal variables that survive a restart. Pause is per chart, the total loss stop is for the whole account.
string PausedVar()   { return "BATMAN_PAUSED_" + (string)AccountInfoInteger(ACCOUNT_LOGIN) + (isBTC ? "_BTC" : ""); }
string HardStopVar() { return "BATMAN_HARDSTOP_" + (string)AccountInfoInteger(ACCOUNT_LOGIN); }

int DayKeyOf(const datetime t)
  {
   MqlDateTime d; TimeToStruct(t, d);
   return d.year * 10000 + d.mon * 100 + d.day;
  }

string Iso(const datetime t)
  {
   // Server time written as ISO 8601 (no zone conversion; server time is what MT5 shows)
   string s = TimeToString(t, TIME_DATE | TIME_SECONDS);   // 2026.12.19 15:30:00
   StringReplace(s, ".", "-");
   StringReplace(s, " ", "T");
   return s;
  }

string JsonEsc(string s)
  {
   StringReplace(s, "\\", "\\\\");
   StringReplace(s, "\"", "'");
   return s;
  }

void Log(const string msg)
  {
   string line = TimeToString(TimeCurrent(), TIME_DATE | TIME_SECONDS) + "  " + msg;
   Print("[BATMAN] ", msg);
   int n = ArraySize(logLines);
   if(n >= 40)
     {
      for(int i = 1; i < n; i++) logLines[i - 1] = logLines[i];
      logLines[n - 1] = line;
     }
   else
     {
      ArrayResize(logLines, n + 1);
      logLines[n] = line;
     }
  }

void AppendLine(const string path, const string header, const string line)
  {
   int h = FileOpen(path, FILE_READ | FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE) { Print("[BATMAN] cannot open ", path, " err ", GetLastError()); return; }
   if(FileSize(h) == 0) FileWriteString(h, header + "\n");
   FileSeek(h, 0, SEEK_END);
   FileWriteString(h, line + "\n");
   FileClose(h);
  }

void WriteText(const string path, const string text)
  {
   int h = FileOpen(path, FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE) { Print("[BATMAN] cannot write ", path, " err ", GetLastError()); return; }
   FileWriteString(h, text);
   FileClose(h);
  }

void WriteLines(const string path, const string header, const string &rows[])
  {
   int h = FileOpen(path, FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE) { Print("[BATMAN] cannot write ", path, " err ", GetLastError()); return; }
   FileWriteString(h, header + "\n");
   for(int i = 0; i < ArraySize(rows); i++) FileWriteString(h, rows[i] + "\n");
   FileClose(h);
  }

string StrategyName()
  {
   return InpStrategy == STRAT_RIZZY ? "Little Rizzy" : InpStrategy == STRAT_SCALP ? "Gold Scalper" : "EMA crossover";
  }

//--- Entry deals that count for "max trades per day": a scalper basket is one trade
bool IsNewTrade(const ulong deal)
  {
   return HistoryDealGetInteger(deal, DEAL_ENTRY) == DEAL_ENTRY_IN && HistoryDealGetString(deal, DEAL_COMMENT) != SCALP_TAG + " add";
  }

int CountMyPositions()
  {
   int c = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetInteger(POSITION_MAGIC) == InpMagic && PositionGetString(POSITION_SYMBOL) == _Symbol) c++;
     }
   return c;
  }

void CloseAll(const string why)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic || PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(trade.PositionClose(t)) Log("Closed position " + (string)t + " (" + why + ")");
      else Log("Close failed " + (string)t + " retcode " + (string)trade.ResultRetcode());
     }
  }

//--- money lost per 1.0 lot if price moves `dist` against us
double LossPerLot(const double dist)
  {
   // Exact money loss of 1 lot over 'dist' price units (handles contract size and currency)
   double px = SymbolInfoDouble(_Symbol, SYMBOL_BID), p = 0;
   if(px > dist && dist > 0 && OrderCalcProfit(ORDER_TYPE_BUY, _Symbol, 1.0, px, px - dist, p) && p < 0)
      return -p;
   double tickSize = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double tickVal  = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE_LOSS);
   if(tickVal <= 0) tickVal = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   if(tickSize <= 0 || tickVal <= 0) return 0;
   return dist / tickSize * tickVal;
  }

double NormalizeLot(double lots)
  {
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vmax = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(step <= 0) step = 0.01;
   lots = MathFloor(lots / step + 1e-9) * step;
   lots = MathMin(lots, MathMin(vmax, InpMaxLot));
   if(lots < vmin) return 0;
   return NormalizeDouble(lots, 2);
  }

//--- Rebuild day state (also after a restart in the middle of a day)
void StartDay()
  {
   datetime now = TimeCurrent();
   dayKey = DayKeyOf(now);
   dayBlocked = false;
   tradesToday = 0;
   datetime dayStart = StringToTime(TimeToString(now, TIME_DATE));
   double closedToday = 0;
   if(HistorySelect(dayStart, now + 60))
     {
      int n = HistoryDealsTotal();
      for(int i = 0; i < n; i++)
        {
         ulong d = HistoryDealGetTicket(i);
         long type = HistoryDealGetInteger(d, DEAL_TYPE);
         if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL) continue;
         closedToday += HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP) + HistoryDealGetDouble(d, DEAL_COMMISSION);
         if(HistoryDealGetInteger(d, DEAL_MAGIC) == InpMagic && HistoryDealGetString(d, DEAL_SYMBOL) == _Symbol && IsNewTrade(d)) tradesToday++;
        }
     }
   dayStartBal = AccountInfoDouble(ACCOUNT_BALANCE) - closedToday;
   if(isTester) { btDays++; WriteProgress(); }
   Log("New day " + (string)dayKey + ": start balance " + DoubleToString(dayStartBal, 2) + ", trades so far " + (string)tradesToday);
  }

//+------------------------------------------------------------------+
//| Init / deinit                                                    |
//+------------------------------------------------------------------+
int OnInit()
  {
   isTester = (bool)MQLInfoInteger(MQL_TESTER);
   // Bitcoin itself, also with a broker suffix, but not funds or shares such as BTC, FBTC or XBTY
   isBTC = StringFind(_Symbol, "BTCUSD") == 0 || StringFind(_Symbol, "XBTUSD") == 0 ||
           (SymbolInfoString(_Symbol, SYMBOL_CURRENCY_BASE) == "BTC" && SymbolInfoString(_Symbol, SYMBOL_CURRENCY_PROFIT) == "USD");
   sigTF = (InpTF == PERIOD_CURRENT) ? (ENUM_TIMEFRAMES)_Period : InpTF;
   trade.SetExpertMagicNumber(InpMagic);
   trade.SetDeviationInPoints(50);

   bool scalper = InpStrategy == STRAT_SCALP;
   if(scalper && PeriodSeconds(InpScBiasTF) < PeriodSeconds(sigTF))
     { Print("[BATMAN] Gold Scalper: the trend timeframe is shorter than the signal timeframe"); return INIT_PARAMETERS_INCORRECT; }
   ENUM_TIMEFRAMES emaTF = scalper ? InpScBiasTF : sigTF;
   hFast = iMA(_Symbol, emaTF, InpFastEMA, 0, MODE_EMA, PRICE_CLOSE);
   hSlow = iMA(_Symbol, emaTF, InpSlowEMA, 0, MODE_EMA, PRICE_CLOSE);
   hATR  = iATR(_Symbol, sigTF, InpATRPeriod);
   hBasis = iMA(_Symbol, sigTF, InpBBPeriod, 0, MODE_SMA, PRICE_CLOSE);
   if(hFast == INVALID_HANDLE || hSlow == INVALID_HANDLE || hATR == INVALID_HANDLE || hBasis == INVALID_HANDLE)
     { Print("[BATMAN] indicator handle failed"); return INIT_FAILED; }

   string login = (string)AccountInfoInteger(ACCOUNT_LOGIN);
   string gvInit = "BATMAN_INIT_" + login;
   if(InpInitialBalance > 0) initBal = InpInitialBalance;
   else if(!isTester && GlobalVariableCheck(gvInit)) initBal = GlobalVariableGet(gvInit);
   else
     {
      initBal = AccountInfoDouble(ACCOUNT_BALANCE);
      if(!isTester) GlobalVariableSet(gvInit, initBal);
     }

   if(!isTester)
     {
      paused   = GlobalVariableCheck(PausedVar())   && GlobalVariableGet(PausedVar()) > 0;
      hardStop = GlobalVariableCheck(HardStopVar()) && GlobalVariableGet(HardStopVar()) > 0;
      FolderCreate(InpFolder, FILE_COMMON);
      FolderCreate(LiveDir(), FILE_COMMON);
      EventSetTimer(2);
     }
   else
     {
      btPeakEq = initBal;
      btFirstTime = TimeCurrent();
      if(InpSavePrices && !MQLInfoInteger(MQL_OPTIMIZATION))
        {
         FolderCreate(InpFolder, FILE_COMMON);
         FolderCreate(InpFolder + "\\prices", FILE_COMMON);
         btPrices = FileOpen(InpFolder + "\\prices\\" + _Symbol + ".csv", FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON);
         if(btPrices == INVALID_HANDLE) Log("Cannot save prices, error " + (string)GetLastError());
         else FileWriteString(btPrices, "time,open,high,low,close,spread\n");
        }
     }

   aiDir = 0; aiId = ""; aiState = ""; aiNote = "";    // kept by MT5 when only the account or chart changes
   StartDay();
   Log("Started on " + _Symbol + " " + EnumToString(sigTF) + (isTester ? " [TESTER]" : " [LIVE]") +
       ", " + StrategyName() + ", initial balance " + DoubleToString(initBal, 2) + (paused ? ", PAUSED" : ""));
   if(!isTester) WriteStatus(false);
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   if(reason == REASON_INITFAILED) return;             // nothing ran, so there is nothing to write
   if(isTester) { SavePrices(true); WriteBacktest(); }
   else
     {
      Log("Stopped (reason " + (string)reason + ")");
      WriteStatus(true);
     }
   IndicatorRelease(hFast); IndicatorRelease(hSlow); IndicatorRelease(hATR); IndicatorRelease(hBasis);
  }

//--- One row per 15 seconds with ticks: server time (unix), bid open/high/low/close, widest spread
void SavePrices(const bool finish = false)
  {
   if(btPrices == INVALID_HANDLE) return;
   long slot = (long)TimeCurrent() / 15;
   if(btSlot != 0 && (finish || slot != btSlot))
     {
      FileWriteString(btPrices, (string)(btSlot * 15) + "," + DoubleToString(btO, _Digits) + "," + DoubleToString(btH, _Digits) + "," +
                      DoubleToString(btL, _Digits) + "," + DoubleToString(btC, _Digits) + "," + DoubleToString(btSpread, _Digits) + "\n");
      btSlot = 0;
     }
   if(finish) { FileClose(btPrices); btPrices = INVALID_HANDLE; return; }
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID), spread = SymbolInfoDouble(_Symbol, SYMBOL_ASK) - bid;
   if(btSlot == 0) { btSlot = slot; btO = btH = btL = bid; btSpread = spread; }
   btH = MathMax(btH, bid); btL = MathMin(btL, bid); btC = bid; btSpread = MathMax(btSpread, spread);
  }

//+------------------------------------------------------------------+
//| Guards                                                           |
//+------------------------------------------------------------------+
void CheckGuards()
  {
   if(DayKeyOf(TimeCurrent()) != dayKey) StartDay();

   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   double dayLoss = dayStartBal - eq;

   if(isTester)
     {
      // Firm rule tracking for the report
      double dayPct = dayLoss / initBal * 100.0;
      if(dayPct > btWorstDayPct) btWorstDayPct = dayPct;
      if(eq > btPeakEq) btPeakEq = eq;
      double dd = (btPeakEq - eq) / initBal * 100.0;
      if(dd > btMaxDDPct) btMaxDDPct = dd;
      string dayTag = "\"max_daily_loss\",\"date\":\"" + (string)dayKey + "\"";
      if(dayPct >= InpFirmDailyPct && StringFind(btBreaches, dayTag) < 0)
         btBreaches += (btBreaches == "" ? "" : ",") + "{\"rule\":" + dayTag + ",\"value\":" + DoubleToString(dayPct, 2) + "}";
      if((initBal - eq) / initBal * 100.0 >= InpFirmMaxPct && StringFind(btBreaches, "max_total_loss") < 0)
         btBreaches += (btBreaches == "" ? "" : ",") + "{\"rule\":\"max_total_loss\",\"date\":\"" + (string)dayKey + "\",\"value\":" + DoubleToString((initBal - eq) / initBal * 100.0, 2) + "}";
      if((AccountInfoDouble(ACCOUNT_BALANCE) - initBal) / initBal * 100.0 >= InpFirmTargetPct) btTargetHit = true;
     }

   // The EA on the other chart may have reached the total loss stop, or the portal may have reset it there
   if(!isTester)
     {
      bool stopped = GlobalVariableCheck(HardStopVar()) && GlobalVariableGet(HardStopVar()) > 0;
      if(stopped && !hardStop)
        {
         blockReason = "Max drawdown stop, set by the EA on the other chart";
         Log(blockReason + " - closing everything, EA stopped");
         CloseAll("max drawdown");
        }
      hardStop = stopped;
     }

   if(!hardStop && eq <= initBal * (1.0 - InpMaxStopPct / 100.0))
     {
      hardStop = true;
      blockReason = "Max drawdown stop reached (" + DoubleToString(InpMaxStopPct, 1) + "%)";
      Log(blockReason + " - closing everything, EA stopped");
      CloseAll("max drawdown");
      if(!isTester) GlobalVariableSet(HardStopVar(), 1);
     }
   else if(!dayBlocked && dayLoss >= initBal * InpDailyStopPct / 100.0)
     {
      dayBlocked = true;
      blockReason = "Daily stop reached (" + DoubleToString(InpDailyStopPct, 1) + "%)";
      Log(blockReason + " - closing everything until tomorrow");
      CloseAll("daily stop");
     }

   // The other chart's losses can trigger a stop while this market is closed: try again until the trades are gone
   if(!isTester && (hardStop || dayBlocked) && CountMyPositions() > 0 && GetTickCount64() - lastCloseTry >= 30000)
     {
      lastCloseTry = GetTickCount64();
      CloseAll("loss stop");
     }

   MqlDateTime t; TimeToStruct(TimeCurrent(), t);
   if(t.day_of_week == 5 && t.hour >= InpFridayCloseHour && CountMyPositions() > 0)
      CloseAll("friday close");
  }

//--- Why no order may be sent now. `add` = it adds to an open scalper basket, which is not a new trade.
string EntryBlock(const bool add = false)
  {
   MqlDateTime t; TimeToStruct(TimeCurrent(), t);
   if(isBTC && !isTester && AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO) return "BTC trades on demo accounts only";
   if(hardStop)   return "Max drawdown stop";
   if(paused)     return "Paused from portal";
   if(dayBlocked) return "Daily stop";
   if(!add && tradesToday >= InpMaxTradesDay) return "Max trades for today";
   if(t.day_of_week == 0 || t.day_of_week == 6) return "Weekend";
   if(t.day_of_week == 5 && t.hour >= InpFridayCloseHour) return "Friday close";
   if(t.hour < InpStartHour || t.hour >= InpEndHour) return "Outside session";
   return "";
  }

//+------------------------------------------------------------------+
//| Entry rules: +1 buy, -1 sell, 0 nothing. They look at closed     |
//| bars only and set the stop and target prices.                    |
//+------------------------------------------------------------------+
int EmaSignal(double &sl, double &tp, string &why)
  {
   double f[], s[], a[];
   ArraySetAsSeries(f, true); ArraySetAsSeries(s, true); ArraySetAsSeries(a, true);
   if(CopyBuffer(hFast, 0, 1, 2, f) < 2 || CopyBuffer(hSlow, 0, 1, 2, s) < 2 || CopyBuffer(hATR, 0, 1, 1, a) < 1) return 0;

   int dir = 0;
   if(f[1] <= s[1] && f[0] > s[0]) dir = 1;
   if(f[1] >= s[1] && f[0] < s[0]) dir = -1;
   if(dir == 0) return 0;

   double dist = a[0] * InpSLATRMult;
   double stopsLevel = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point;
   if(dist < stopsLevel * 1.2) dist = stopsLevel * 1.2;
   double p = SymbolInfoDouble(_Symbol, dir > 0 ? SYMBOL_ASK : SYMBOL_BID);
   sl = p - dir * dist;
   tp = p + dir * dist * InpRR;
   why = "EMA" + (string)InpFastEMA + "/" + (string)InpSlowEMA + " cross " + (dir > 0 ? "up" : "down");
   return dir;
  }

//--- Newest confirmed swing: a bar whose high (sign +1) or low (sign -1) stands out from `n`
//    bars on each side. x[0] is the last closed bar, so the first candidate is x[n]. Between
//    equal prices the newest bar is the swing. Returns 0 when there is none.
double LastSwing(const double &x[], const int count, const int n, const int sign)
  {
   for(int i = n; i + n < count; i++)
     {
      bool ok = true;
      for(int k = 1; k <= n && ok; k++)
         ok = (x[i] - x[i - k]) * sign > 0 && (x[i] - x[i + k]) * sign >= 0;
      if(ok) return x[i];
     }
   return 0;
  }

//--- Stop and exit price of a Little Rizzy trade. False when the trade must be skipped.
bool RizzyLevels(const int dir, const double close, const double swingHigh, const double swingLow, double &sl, double &tp)
  {
   double swing = MathAbs(swingHigh - swingLow);
   sl = dir > 0 ? swingLow : swingHigh;
   double risk = (close - sl) * dir;
   if(risk <= 0) return false;                         // price is already beyond the stop
   if(InpRiskInSwing && risk > swing) return false;
   double target = InpCustomRR ? risk * InpRizzyRR : swing;
   if(InpEarlyExit) target *= InpEarlyExitPct / 100.0;
   tp = close + dir * target;
   return true;
  }

int RizzySignal(double &sl, double &tp, string &why)
  {
   double b[];
   MqlRates r[];
   ArraySetAsSeries(b, true); ArraySetAsSeries(r, true);
   if(CopyBuffer(hBasis, 0, 1, 2, b) < 2 || CopyRates(_Symbol, sigTF, 1, 2, r) < 2) return 0;

   // The close crosses the middle line and the bar points the same way
   int dir = 0;
   if(r[1].close <= b[1] && r[0].close > b[0] && r[0].close > r[0].open) dir = 1;
   if(r[1].close >= b[1] && r[0].close < b[0] && r[0].close < r[0].open) dir = -1;
   if(dir == 0) return 0;

   double h[], l[];
   ArraySetAsSeries(h, true); ArraySetAsSeries(l, true);
   int lookback = 1000;                                // bars searched; a swing is normally within the last 50
   int highs = CopyHigh(_Symbol, sigTF, 1, lookback, h), lows = CopyLow(_Symbol, sigTF, 1, lookback, l);
   double swingHigh = LastSwing(h, highs, InpPivotBars, 1);
   double swingLow  = LastSwing(l, lows, InpPivotBars, -1);
   if(swingHigh <= 0 || swingLow <= 0) return 0;       // not enough history yet
   if(!RizzyLevels(dir, r[0].close, swingHigh, swingLow, sl, tp))
     { Log("Little Rizzy " + (dir > 0 ? "BUY" : "SELL") + " skipped: stop does not fit the swing"); return 0; }
   why = "Little Rizzy " + string(dir > 0 ? "up" : "down");
   return dir;
  }

//+------------------------------------------------------------------+
//| Size, check and send one trade. Returns "" or why there is none. |
//+------------------------------------------------------------------+
string OpenTrade(const int dir, double sl, double tp, const string why)
  {
   string side = dir > 0 ? "BUY" : "SELL";

   // Little Rizzy levels come from the chart, so the price can already be at or past one of them
   double price = SymbolInfoDouble(_Symbol, dir > 0 ? SYMBOL_ASK : SYMBOL_BID);
   double dist  = (price - sl) * dir;
   double stopsLevel = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point;
   if(dist <= stopsLevel || (tp - price) * dir <= stopsLevel)
     return "Trade skipped: price too close to its stop or target";

   double bal = AccountInfoDouble(ACCOUNT_BALANCE);
   double perLot = LossPerLot(dist);
   if(perLot <= 0) return "Cannot compute tick value - trade skipped";

   double lots = InpUseFixedLot ? InpFixedLot : bal * InpRiskPct / 100.0 / perLot;
   lots = NormalizeLot(lots);
   if(lots <= 0) return "Lot too small for this risk - trade skipped";

   double riskMoney = perLot * lots;
   if(riskMoney > bal * InpMaxRiskPct / 100.0)
     return "Trade skipped: stop would risk " + DoubleToString(riskMoney / bal * 100.0, 2) + "% (> max " + DoubleToString(InpMaxRiskPct, 2) + "%)";

   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   double roomToday = initBal * InpDailyStopPct / 100.0 - (dayStartBal - eq);
   if(riskMoney > roomToday)
     return "Trade skipped: not enough daily loss room left";

   sl = NormalizeDouble(sl, _Digits);
   tp = NormalizeDouble(tp, _Digits);
   bool ok = dir > 0 ? trade.Buy(lots, _Symbol, price, sl, tp, why) : trade.Sell(lots, _Symbol, price, sl, tp, why);
   if(ok && (trade.ResultRetcode() == TRADE_RETCODE_DONE || trade.ResultRetcode() == TRADE_RETCODE_PLACED))
     {
      blockReason = "";
      Log(side + " " + DoubleToString(lots, 2) + " lot, risk " + DoubleToString(riskMoney, 2));
      return "";
     }
   return "Order failed, retcode " + (string)trade.ResultRetcode() + " " + trade.ResultRetcodeDescription();
  }

//+------------------------------------------------------------------+
//| Gold Scalper: small entries with the move, managed as one basket |
//+------------------------------------------------------------------+
struct Basket
  {
   int      count;
   int      dir;
   double   lots;
   double   profit;      // floating, with swap
   double   stopRisk;    // loss from the entry prices when every stop is hit
   double   openRisk;    // loss from the price now when every stop is hit
   datetime start;       // first entry
   datetime last;        // newest entry
   double   lastPrice;
  };

void ReadBasket(Basket &b)
  {
   ZeroMemory(b);
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0 || PositionGetInteger(POSITION_MAGIC) != InpMagic || PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(StringFind(PositionGetString(POSITION_COMMENT), SCALP_TAG) != 0) continue;
      double open = PositionGetDouble(POSITION_PRICE_OPEN), sl = PositionGetDouble(POSITION_SL), vol = PositionGetDouble(POSITION_VOLUME);
      datetime at = (datetime)PositionGetInteger(POSITION_TIME);
      b.dir = PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? 1 : -1;
      b.lots     += vol;
      b.profit   += PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
      b.stopRisk += LossPerLot(MathAbs(open - sl)) * vol;
      b.openRisk += LossPerLot(MathAbs(PositionGetDouble(POSITION_PRICE_CURRENT) - sl)) * vol;
      if(b.count == 0 || at < b.start) b.start = at;
      if(b.count == 0 || at > b.last || (at == b.last && (open - b.lastPrice) * b.dir > 0)) { b.last = at; b.lastPrice = open; }
      b.count++;
     }
  }

double ActiveCapital() { return AccountInfoDouble(ACCOUNT_BALANCE) * InpScActivePct / 100.0; }

//--- Judge the last closed candle. False = the trend timeframe is not up to date yet, ask again on the next tick.
bool ScalperJudge(const datetime bar)
  {
   datetime trendBar = iTime(_Symbol, InpScBiasTF, 0);
   if(trendBar > bar || bar >= trendBar + PeriodSeconds(InpScBiasTF)) return false;
   double f[], s[], a[], c[];
   MqlRates r[];
   ArraySetAsSeries(c, true); ArraySetAsSeries(r, true);
   if(CopyBuffer(hFast, 0, 1, 1, f) < 1 || CopyBuffer(hSlow, 0, 1, 1, s) < 1 || CopyBuffer(hATR, 0, 1, 1, a) < 1 ||
      CopyClose(_Symbol, InpScBiasTF, 1, 2, c) < 2 || CopyRates(_Symbol, sigTF, 1, 2, r) < 2) return false;

   scTrend = 0;
   if(c[0] > f[0] && f[0] > s[0] && c[0] > c[1]) scTrend = 1;
   if(c[0] < f[0] && f[0] < s[0] && c[0] < c[1]) scTrend = -1;

   // A strong candle with the trend that closes beyond the candle before it
   scSignal = 0;
   scATR = a[0];
   if(scATR <= 0 || scTrend == 0) return true;
   bool strong = (r[0].close - r[0].open) * scTrend >= scATR * InpScBodyATR && r[0].high - r[0].low >= scATR * InpScRangeATR;
   bool beyond = scTrend > 0 ? r[0].close > r[1].high : r[0].close < r[1].low;
   if(strong && beyond) scSignal = scTrend;
   return true;
  }

//--- Why the open basket has to be closed now, "" = keep it
string ScalperExit(const Basket &b)
  {
   double active = ActiveCapital() / 100.0;
   if(b.profit >= active * InpScTargetPct)  return "basket target";
   if(b.profit <= -active * InpScStopPct)   return "basket stop";
   if(scPeak >= active * InpScTrailPct && b.profit <= scPeak - active * InpScGivePct) return "profit given back";
   if(InpScMaxMinutes > 0 && TimeCurrent() - b.start >= InpScMaxMinutes * 60) return "time";
   if(InpScTrendExit && scTrend == -b.dir)  return "trend turned";
   return "";
  }

void ScalperClose()
  {
   if(TimeCurrent() < scRetryAt) return;
   bool ok = true;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0 || PositionGetInteger(POSITION_MAGIC) != InpMagic || PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(StringFind(PositionGetString(POSITION_COMMENT), SCALP_TAG) != 0) continue;
      if(!trade.PositionClose(t)) { ok = false; Log("Close failed " + (string)t + " retcode " + (string)trade.ResultRetcode()); }
     }
   if(!ok) scRetryAt = TimeCurrent() + 2;
  }

//--- Size and send one entry. Returns "" or why there is none.
//    Every order carries a stop at the broker, and it is only sent while all stops of the basket
//    together stay inside the basket stop, today's loss room and the total loss room.
string ScalperOpen(const int dir, const Basket &b)
  {
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK), bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   if(ask - bid > scATR * InpScSpreadATR) return "spread too wide";
   double price = dir > 0 ? ask : bid;
   double dist  = MathMax(scATR * InpSLATRMult, SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point * 1.2);
   double perLot = LossPerLot(dist), margin = 0;
   if(perLot <= 0 || !OrderCalcMargin(dir > 0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, _Symbol, 1.0, price, margin) || margin <= 0)
      return "cannot compute risk or margin";

   double active = ActiveCapital(), eq = AccountInfoDouble(ACCOUNT_EQUITY), vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double basketRoom = MathMin(active * InpScStopPct, AccountInfoDouble(ACCOUNT_BALANCE) * InpMaxRiskPct) / 100.0 - b.stopRisk;
   double dayRoom    = initBal * InpDailyStopPct / 100.0 - (dayStartBal - eq) - b.openRisk;
   double totalRoom  = eq - initBal * (1.0 - InpMaxStopPct / 100.0) - b.openRisk;
   if(b.count == 0 && totalRoom < vmin * perLot)
     {
      // Not even the smallest trade fits above the total stop, so the EA is finished: say so instead of skipping forever
      hardStop = true;
      if(!isTester) GlobalVariableSet(HardStopVar(), 1);
      blockReason = "Max drawdown stop (" + DoubleToString(InpMaxStopPct, 1) + "%): no room left for the smallest trade";
      Log(blockReason + " - EA stopped");
      return "max drawdown stop";
     }
   double maxByRisk  = MathMin(basketRoom, MathMin(dayRoom, totalRoom)) / perLot;
   double maxLots    = MathMin(maxByRisk, MathMin(active * InpScBasketPct / 100.0 / margin, InpMaxLot) - b.lots);

   // The entry size is often below the smallest lot on a small account. Use the smallest lot then, if it fits the limits.
   double lots = NormalizeLot(MathMin(maxLots, MathMax(vmin, active * InpScEntryPct / 100.0 / margin)));
   if(lots <= 0) return "no risk or margin room left for the smallest lot";

   double sl = NormalizeDouble(price - dir * dist, _Digits);
   string tag = b.count == 0 ? SCALP_TAG : SCALP_TAG + " add";
   bool ok = dir > 0 ? trade.Buy(lots, _Symbol, price, sl, 0, tag) : trade.Sell(lots, _Symbol, price, sl, 0, tag);
   if(!ok || (trade.ResultRetcode() != TRADE_RETCODE_DONE && trade.ResultRetcode() != TRADE_RETCODE_PLACED))
     {
      scRetryAt = TimeCurrent() + MathMax(InpScGapSec, 5);     // never flood the broker with orders
      return "order failed, retcode " + (string)trade.ResultRetcode() + " " + trade.ResultRetcodeDescription();
     }
   blockReason = "";
   scEntries++;
   Log((dir > 0 ? "BUY " : "SELL ") + DoubleToString(lots, 2) + " lot, entry " + (string)scEntries + " of the basket, risk " + DoubleToString(perLot * lots, 2));
   return "";
  }

void ScalperTick(const datetime bar, const bool newBar)
  {
   if(newBar) { scReady = false; scSignal = 0; scUsed = false; scSkip = ""; }
   if(!scReady)
     {
      scReady = ScalperJudge(bar);
      if(scReady && scSignal != 0)
         lastSignal = (scSignal > 0 ? "BUY" : "SELL") + string(" @ ") + TimeToString(bar, TIME_DATE | TIME_MINUTES);
     }

   Basket b;
   ReadBasket(b);
   if(b.count == 0) { scEntries = 0; scPeak = 0; scClosing = ""; }
   else
     {
      scEntries = MathMax(scEntries, b.count);
      scPeak = MathMax(scPeak, b.profit);
      if(scClosing == "")
        {
         scClosing = ScalperExit(b);
         if(scClosing != "") { scRetryAt = 0; Log("Basket closed (" + scClosing + "): " + DoubleToString(b.profit, 2)); }
        }
      if(scClosing != "") { ScalperClose(); return; }
     }

   if(!scReady || scSignal == 0 || TimeCurrent() < scRetryAt) return;
   if(b.count == 0)
     {
      if(scUsed || CountMyPositions() > 0) return;     // one basket per signal candle, none beside an AI trade
     }
   else
     {
      if(scSignal != b.dir || scEntries >= InpScMaxEntries) return;
      if(b.count < scEntries) return;                  // a stop was hit: this basket gets no more entries
      if(TimeCurrent() - b.last < InpScGapSec) return;
      double price = SymbolInfoDouble(_Symbol, b.dir > 0 ? SYMBOL_ASK : SYMBOL_BID);
      if((price - b.lastPrice) * b.dir < scATR * InpScAddATR) return;
     }

   string err = EntryBlock(b.count > 0);
   if(err != "") blockReason = err;
   else err = ScalperOpen(scSignal, b);
   if(err == "") scUsed = true;
   else if(err != scSkip) { scSkip = err; Log("Scalper entry skipped: " + err); }
  }

//+------------------------------------------------------------------+
//| AI idea: wait for the entry price, then trade it through the     |
//| same guards, lot size and risk checks as every other trade.      |
//+------------------------------------------------------------------+
void EndIdea(const string state, const string note)
  {
   aiState = state; aiNote = note; aiDir = 0;
   Log("AI idea " + aiId + " " + state + (note == "" ? "" : ": " + note));
  }

//--- Take an idea (or a cancel) from the portal
void ReadIdea()
  {
   string path = LivePath("ai_idea.txt");
   if(!FileIsExist(path, FILE_COMMON)) return;
   int h = FileOpen(path, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE) return;
   string id = "", symbol = "", side = "";
   long login = 0;
   bool cancel = false;
   double entry = 0, sl = 0, tp = 0;
   datetime expires = 0;
   while(!FileIsEnding(h))
     {
      string kv[];
      if(StringSplit(FileReadString(h), '=', kv) != 2) continue;
      if(kv[0] == "cancel")       cancel = true;
      else if(kv[0] == "id")      id = kv[1];
      else if(kv[0] == "symbol")  symbol = kv[1];
      else if(kv[0] == "side")    side = kv[1];
      else if(kv[0] == "login")   login = StringToInteger(kv[1]);
      else if(kv[0] == "entry")   entry = StringToDouble(kv[1]);
      else if(kv[0] == "sl")      sl = StringToDouble(kv[1]);
      else if(kv[0] == "tp")      tp = StringToDouble(kv[1]);
      else if(kv[0] == "expires") expires = (datetime)StringToInteger(kv[1]);
     }
   FileClose(h);
   FileDelete(path, FILE_COMMON);
   if(cancel) { if(aiDir != 0) EndIdea("cancelled", "Cancelled in the portal"); return; }
   if(id == "" || id == aiId) return;                  // never take the same idea twice

   aiId = id;
   int dir = side == "buy" ? 1 : side == "sell" ? -1 : 0;
   if(AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO) { EndIdea("cancelled", "Not a demo account"); return; }
   if(login != AccountInfoInteger(ACCOUNT_LOGIN) || symbol != _Symbol)   { EndIdea("cancelled", "Made for another account or symbol"); return; }
   if(dir == 0 || sl <= 0 || tp <= 0 || (entry - sl) * dir <= 0 || (tp - entry) * dir <= 0) { EndIdea("cancelled", "Wrong prices"); return; }
   if(expires <= TimeGMT()) { EndIdea("cancelled", "Too old"); return; }
   double p = SymbolInfoDouble(_Symbol, dir > 0 ? SYMBOL_ASK : SYMBOL_BID);
   aiEntry = entry; aiSL = sl; aiTP = tp; aiExpires = expires;
   aiFrom = p > entry ? -1 : 1;
   aiDir = dir; aiState = "waiting"; aiNote = "";
   Log("AI idea " + id + ": " + side + " at " + DoubleToString(entry, _Digits) + ", stop " + DoubleToString(sl, _Digits) + ", target " + DoubleToString(tp, _Digits));
  }

void CheckIdea()
  {
   if(aiDir == 0) return;
   if(TimeGMT() >= aiExpires) { EndIdea("cancelled", "Price did not reach the entry in time"); return; }
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double p = SymbolInfoDouble(_Symbol, aiDir > 0 ? SYMBOL_ASK : SYMBOL_BID);
   if((bid - aiTP) * aiDir >= 0 || (bid - aiSL) * aiDir <= 0) { EndIdea("cancelled", "Price reached the stop or target before the entry"); return; }
   if((p - aiEntry) * aiFrom < 0) return;              // not there yet
   if(MathAbs(p - aiEntry) > 0.25 * MathAbs(aiEntry - aiSL)) { EndIdea("cancelled", "Price jumped past the entry"); return; }
   string err = AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO ? "Not a demo account" : EntryBlock();
   if(err == "" && CountMyPositions() > 0) err = "A position is already open";
   if(err == "") err = OpenTrade(aiDir, aiSL, aiTP, "AI " + aiId);
   if(err == "") EndIdea("traded", "");
   else EndIdea("cancelled", err);
  }

//--- Prices for the portal's AI research: [server time, open, high, low, close], oldest first
void WriteMarket()
  {
   if(marketAt > 0 && GetTickCount64() - marketAt < 60000) return;
   marketAt = GetTickCount64();
   ENUM_TIMEFRAMES tfs[] = {PERIOD_M5, PERIOD_M15, PERIOD_H1, PERIOD_H4, PERIOD_D1};
   int counts[] = {288, 64, 48, 42, 30};
   datetime now = TimeTradeServer();
   string js = "{\"symbol\":\"" + _Symbol + "\",\"digits\":" + (string)_Digits + ",\"time\":" + (string)(long)now +
               ",\"tick_time\":" + (string)SymbolInfoInteger(_Symbol, SYMBOL_TIME) +
               ",\"gmt_offset\":" + (string)(long)(MathRound((double)(now - TimeGMT()) / 1800.0) * 1800) +
               ",\"bid\":" + DoubleToString(SymbolInfoDouble(_Symbol, SYMBOL_BID), _Digits) +
               ",\"ask\":" + DoubleToString(SymbolInfoDouble(_Symbol, SYMBOL_ASK), _Digits) + ",\"candles\":{";
   for(int k = 0; k < ArraySize(tfs); k++)
     {
      MqlRates r[];
      int n = CopyRates(_Symbol, tfs[k], 0, counts[k], r);
      js += (k == 0 ? "\"" : ",\"") + TfName(tfs[k]) + "\":[";
      for(int i = 0; i < n; i++)
         js += (i == 0 ? "[" : ",[") + (string)(long)r[i].time + "," + DoubleToString(r[i].open, _Digits) + "," + DoubleToString(r[i].high, _Digits) +
               "," + DoubleToString(r[i].low, _Digits) + "," + DoubleToString(r[i].close, _Digits) + "]";
      js += "]";
     }
   WriteText(LivePath("market.json"), js + "}}");
  }

//+------------------------------------------------------------------+
//| Main loop                                                        |
//+------------------------------------------------------------------+
void OnTick()
  {
   SavePrices();
   CheckGuards();
   CheckIdea();

   datetime bar = iTime(_Symbol, sigTF, 0);
   bool newBar = bar != 0 && bar != lastBar;
   if(newBar) lastBar = bar;
   if(InpStrategy == STRAT_SCALP && lastBar != 0) ScalperTick(lastBar, newBar);
   if(!newBar) return;

   if(isTester)
     {
      int n = ArraySize(btEquity);
      ArrayResize(btEquity, n + 1, 20000);
      double eq = AccountInfoDouble(ACCOUNT_EQUITY);
      btEquity[n] = Iso(TimeCurrent()) + "," + DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2) + "," +
                    DoubleToString(eq, 2) + "," + DoubleToString(btPeakEq > 0 ? (btPeakEq - eq) / btPeakEq * 100.0 : 0, 2);
     }

   if(InpStrategy == STRAT_SCALP) return;              // done above, it works on every tick

   double sl = 0, tp = 0;
   string why = "";
   int dir = InpStrategy == STRAT_RIZZY ? RizzySignal(sl, tp, why) : EmaSignal(sl, tp, why);
   if(dir == 0) return;

   string side = dir > 0 ? "BUY" : "SELL";
   lastSignal = side + " @ " + TimeToString(bar, TIME_DATE | TIME_MINUTES);
   string block = EntryBlock();
   if(block != "") { Log("Signal " + side + " skipped: " + block); blockReason = block; return; }
   if(CountMyPositions() > 0) { Log("Signal skipped: position already open"); return; }

   string err = OpenTrade(dir, sl, tp, why);
   if(err != "") Log(err);
  }

//+------------------------------------------------------------------+
//| Record closed trades                                             |
//+------------------------------------------------------------------+
void OnTradeTransaction(const MqlTradeTransaction &trans, const MqlTradeRequest &req, const MqlTradeResult &res)
  {
   if(trans.type != TRADE_TRANSACTION_DEAL_ADD) return;
   if(!HistoryDealSelect(trans.deal)) return;
   if(HistoryDealGetInteger(trans.deal, DEAL_MAGIC) != InpMagic || HistoryDealGetString(trans.deal, DEAL_SYMBOL) != _Symbol) return;

   long entry = HistoryDealGetInteger(trans.deal, DEAL_ENTRY);
   if(entry == DEAL_ENTRY_IN) { if(IsNewTrade(trans.deal)) tradesToday++; return; }
   if(entry != DEAL_ENTRY_OUT && entry != DEAL_ENTRY_OUT_BY) return;

   ulong outDeal = trans.deal;
   long  posId   = HistoryDealGetInteger(outDeal, DEAL_POSITION_ID);
   double exitPrice = HistoryDealGetDouble(outDeal, DEAL_PRICE);
   datetime exitTime = (datetime)HistoryDealGetInteger(outDeal, DEAL_TIME);
   double vol = HistoryDealGetDouble(outDeal, DEAL_VOLUME);
   double pnl = HistoryDealGetDouble(outDeal, DEAL_PROFIT) + HistoryDealGetDouble(outDeal, DEAL_SWAP) + HistoryDealGetDouble(outDeal, DEAL_COMMISSION);
   long reason = HistoryDealGetInteger(outDeal, DEAL_REASON);
   string sym = HistoryDealGetString(outDeal, DEAL_SYMBOL);

   // Find the entry deal of this position
   double entryPrice = 0, sl = 0, tp = 0;
   datetime entryTime = 0;
   string side = (HistoryDealGetInteger(outDeal, DEAL_TYPE) == DEAL_TYPE_SELL) ? "long" : "short";
   string entryReason = "";
   if(HistorySelectByPosition(posId))
     {
      for(int i = 0; i < HistoryDealsTotal(); i++)
        {
         ulong d = HistoryDealGetTicket(i);
         if(HistoryDealGetInteger(d, DEAL_ENTRY) != DEAL_ENTRY_IN) continue;
         entryPrice = HistoryDealGetDouble(d, DEAL_PRICE);
         entryTime  = (datetime)HistoryDealGetInteger(d, DEAL_TIME);
         sl = HistoryDealGetDouble(d, DEAL_SL);
         tp = HistoryDealGetDouble(d, DEAL_TP);
         entryReason = HistoryDealGetString(d, DEAL_COMMENT);
         break;
        }
     }
   // Fees on the entry deal are counted in commission of the entry; add them
   if(HistorySelectByPosition(posId))
      for(int i = 0; i < HistoryDealsTotal(); i++)
        {
         ulong d = HistoryDealGetTicket(i);
         if(HistoryDealGetInteger(d, DEAL_ENTRY) == DEAL_ENTRY_IN) pnl += HistoryDealGetDouble(d, DEAL_COMMISSION);
        }

   string exitReason = "signal";
   if(reason == DEAL_REASON_SL) exitReason = "sl";
   else if(reason == DEAL_REASON_TP) exitReason = "tp";
   else if(reason == DEAL_REASON_SO) exitReason = "stopout";
   else if(reason == DEAL_REASON_CLIENT || reason == DEAL_REASON_MOBILE || reason == DEAL_REASON_WEB) exitReason = "manual";
   else if(reason == DEAL_REASON_EXPERT) exitReason = "rule";

   double risk = (sl > 0 && entryPrice > 0) ? LossPerLot(MathAbs(entryPrice - sl)) * vol : 0;
   double r = risk > 0 ? pnl / risk : 0;
   StringReplace(entryReason, ",", " ");

   btTradeId++;
   string row = (string)btTradeId + "," + sym + "," + side + "," + Iso(entryTime) + "," + Iso(exitTime) + "," +
                DoubleToString(entryPrice, _Digits) + "," + DoubleToString(exitPrice, _Digits) + "," +
                DoubleToString(vol, 2) + "," + DoubleToString(sl, _Digits) + "," + DoubleToString(tp, _Digits) + "," +
                DoubleToString(pnl, 2) + "," + DoubleToString(r, 2) + "," + exitReason + "," + entryReason;

   if(isTester)
     {
      int n = ArraySize(btTrades);
      ArrayResize(btTrades, n + 1);
      btTrades[n] = row;
     }
   else
     {
      AppendLine(LivePath("trades.csv"),
                 "trade_id,symbol,side,entry_time,exit_time,entry_price,exit_price,volume,stop_loss,take_profit,pnl,r_multiple,exit_reason,entry_reason",
                 row);
      Log("Trade closed: " + side + " " + DoubleToString(pnl, 2) + " (" + exitReason + ")");
     }
  }

//+------------------------------------------------------------------+
//| Live: timer, commands, status                                    |
//+------------------------------------------------------------------+
void OnTimer()
  {
   CheckGuards();
   ReadCommand();
   ReadIdea();
   CheckIdea();
   WriteMarket();
   if(TimeCurrent() - lastEquityWrite >= 60)
     {
      lastEquityWrite = TimeCurrent();
      AppendLine(LivePath("equity.csv"), "time,balance,equity,drawdown_pct",
                 Iso(TimeCurrent()) + "," + DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2) + "," +
                 DoubleToString(AccountInfoDouble(ACCOUNT_EQUITY), 2) + "," +
                 DoubleToString(MathMax(0, (initBal - AccountInfoDouble(ACCOUNT_EQUITY)) / initBal * 100.0), 2));
     }
   WriteStatus(false);
  }

void ReadCommand()
  {
   string path = LivePath("command.txt");
   if(!FileIsExist(path, FILE_COMMON)) return;
   int h = FileOpen(path, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON);
   if(h == INVALID_HANDLE) return;
   string cmd = FileReadString(h);
   FileClose(h);
   FileDelete(path, FILE_COMMON);
   StringTrimLeft(cmd); StringTrimRight(cmd); StringToUpper(cmd);
   string gvPaused = PausedVar();

   if(cmd == "PAUSE")        { paused = true;  GlobalVariableSet(gvPaused, 1); Log("Paused from portal"); }
   else if(cmd == "RESUME")  { paused = false; GlobalVariableSet(gvPaused, 0); Log("Resumed from portal"); }
   else if(cmd == "CLOSEALL"){ paused = true;  GlobalVariableSet(gvPaused, 1); CloseAll("portal"); Log("Close all + pause from portal"); }
   else if(cmd == "RESETSTOP")
     {
      hardStop = false;
      GlobalVariableSet(HardStopVar(), 0);
      Log("Max drawdown stop reset from portal");
     }
   else if(cmd != "") Log("Unknown command: " + cmd);
  }

void WriteStatus(const bool stopping)
  {
   double bal = AccountInfoDouble(ACCOUNT_BALANCE);
   double eq  = AccountInfoDouble(ACCOUNT_EQUITY);
   string state = stopping ? "stopped" : (hardStop ? "hardstop" : (paused ? "paused" : (dayBlocked ? "daystop" : "running")));
   bool algoOn = (bool)TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) && (bool)MQLInfoInteger(MQL_TRADE_ALLOWED);

   string pos = "";
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0 || PositionGetInteger(POSITION_MAGIC) != InpMagic || PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      pos += (pos == "" ? "" : ",") + "{\"ticket\":" + (string)t +
             ",\"symbol\":\"" + PositionGetString(POSITION_SYMBOL) + "\"" +
             ",\"side\":\"" + (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "long" : "short") + "\"" +
             ",\"volume\":" + DoubleToString(PositionGetDouble(POSITION_VOLUME), 2) +
             ",\"open_price\":" + DoubleToString(PositionGetDouble(POSITION_PRICE_OPEN), _Digits) +
             ",\"sl\":" + DoubleToString(PositionGetDouble(POSITION_SL), _Digits) +
             ",\"tp\":" + DoubleToString(PositionGetDouble(POSITION_TP), _Digits) +
             ",\"profit\":" + DoubleToString(PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP), 2) +
             ",\"open_time\":\"" + Iso((datetime)PositionGetInteger(POSITION_TIME)) + "\"}";
     }

   string logs = "";
   for(int i = 0; i < ArraySize(logLines); i++) logs += (i == 0 ? "" : ",") + "\"" + JsonEsc(logLines[i]) + "\"";

   string js = "{";
   js += "\"updated\":\"" + Iso(TimeCurrent()) + "\",";
   js += "\"updated_local_unix\":" + (string)(long)TimeLocal() + ",";
   js += "\"gmt_unix\":" + (string)(long)TimeGMT() + ",";
   js += "\"state\":\"" + state + "\",";
   js += "\"algo_trading_on\":" + (algoOn ? "true" : "false") + ",";
   js += "\"block_reason\":\"" + JsonEsc(blockReason) + "\",";
   js += "\"last_signal\":\"" + JsonEsc(lastSignal) + "\",";
   long mode = AccountInfoInteger(ACCOUNT_TRADE_MODE);
   js += "\"ai\":{\"id\":\"" + JsonEsc(aiId) + "\",\"state\":\"" + aiState + "\",\"note\":\"" + JsonEsc(aiNote) + "\"},";
   js += "\"account\":{\"login\":" + (string)AccountInfoInteger(ACCOUNT_LOGIN) +
         ",\"server\":\"" + JsonEsc(AccountInfoString(ACCOUNT_SERVER)) + "\"" +
         ",\"trade_mode\":\"" + (mode == ACCOUNT_TRADE_MODE_DEMO ? "demo" : mode == ACCOUNT_TRADE_MODE_CONTEST ? "contest" : "real") + "\"" +
         ",\"currency\":\"" + AccountInfoString(ACCOUNT_CURRENCY) + "\"" +
         ",\"balance\":" + DoubleToString(bal, 2) + ",\"equity\":" + DoubleToString(eq, 2) +
         ",\"initial_balance\":" + DoubleToString(initBal, 2) + ",\"day_start_balance\":" + DoubleToString(dayStartBal, 2) + "},";
   js += "\"symbol\":\"" + _Symbol + "\",\"timeframe\":\"" + EnumToString(sigTF) + "\",";
   js += "\"trades_today\":" + (string)tradesToday + ",";
   js += "\"limits\":{\"max_trades_day\":" + (string)InpMaxTradesDay +
         ",\"ea_daily_stop_pct\":" + DoubleToString(InpDailyStopPct, 2) +
         ",\"ea_max_stop_pct\":" + DoubleToString(InpMaxStopPct, 2) +
         ",\"firm_daily_pct\":" + DoubleToString(InpFirmDailyPct, 2) +
         ",\"firm_max_pct\":" + DoubleToString(InpFirmMaxPct, 2) +
         ",\"firm_target_pct\":" + DoubleToString(InpFirmTargetPct, 2) +
         ",\"session\":\"" + (string)InpStartHour + ":00-" + (string)InpEndHour + ":00\"" +
         ",\"lot_mode\":\"" + (InpStrategy == STRAT_SCALP ? "basket, max " + DoubleToString(InpMaxLot, 2) : InpUseFixedLot ? "fixed " + DoubleToString(InpFixedLot, 2) : "risk " + DoubleToString(InpRiskPct, 2) + "%") + "\"},";
   js += "\"positions\":[" + pos + "],";
   js += "\"log\":[" + logs + "]";
   js += "}";
   WriteText(LivePath("status.json"), js);
  }

//+------------------------------------------------------------------+
//| Tester: write results/<run_id>/ (docs/DATA_FORMATS.md)           |
//+------------------------------------------------------------------+
string TfName(ENUM_TIMEFRAMES tf)
  {
   string n = EnumToString(tf);
   StringReplace(n, "PERIOD_", "");
   return n;
  }

//--- Tells the portal how far its backtest is. Called once per simulated day and
//    limited to one write per real second, so it does not slow the test down.
void WriteProgress()
  {
   if(InpRunTag == "" || MQLInfoInteger(MQL_OPTIMIZATION)) return;
   ulong now = GetMicrosecondCount();
   if(btProgressAt == 0)
     {
      FolderCreate(InpFolder, FILE_COMMON);
      FolderCreate(InpFolder + "\\progress", FILE_COMMON);
     }
   else if(now - btProgressAt < 1000000) return;
   btProgressAt = MathMax(now, 1);
   WriteText(InpFolder + "\\progress\\" + InpRunTag + ".json",
             "{\"time\":\"" + Iso(TimeCurrent()) + "\",\"trades\":" + (string)btTradeId +
             ",\"balance\":" + DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2) + "}");
  }

void WriteBacktest()
  {
   datetime endT = TimeCurrent();
   string from = TimeToString(btFirstTime, TIME_DATE); StringReplace(from, ".", "-");
   string to   = TimeToString(endT, TIME_DATE);        StringReplace(to, ".", "-");
   bool rizzy = InpStrategy == STRAT_RIZZY;
   bool scalper = InpStrategy == STRAT_SCALP;
   string setup = scalper ? "scalper-" + TfName(InpScBiasTF) : rizzy ? "rizzy" + (string)InpBBPeriod + "-" + (string)InpPivotBars : "ema" + (string)InpFastEMA + "-" + (string)InpSlowEMA;
   string runId = from + "_to_" + to + "_" + TfName(sigTF) + "_" + setup + "_" + _Symbol + "_" + (string)(GetTickCount() % 100000);
   string dir = InpFolder + "\\results\\" + runId;
   FolderCreate(InpFolder, FILE_COMMON);
   FolderCreate(InpFolder + "\\results", FILE_COMMON);
   FolderCreate(dir, FILE_COMMON);

   // trades.csv
   string t = "trade_id,symbol,side,entry_time,exit_time,entry_price,exit_price,volume,stop_loss,take_profit,pnl,r_multiple,exit_reason,entry_reason\n";
   double gross_win = 0, gross_loss = 0, sumR = 0; int wins = 0, n = ArraySize(btTrades);
   for(int i = 0; i < n; i++)
     {
      t += btTrades[i] + "\n";
      string parts[]; StringSplit(btTrades[i], ',', parts);
      if(ArraySize(parts) >= 12)
        {
         double p = StringToDouble(parts[10]);
         sumR += StringToDouble(parts[11]);
         if(p > 0) { wins++; gross_win += p; } else gross_loss += -p;
        }
     }
   WriteText(dir + "\\trades.csv", t);

   // equity.csv
   WriteLines(dir + "\\equity.csv", "time,balance,equity,drawdown_pct", btEquity);

   double net = AccountInfoDouble(ACCOUNT_BALANCE) - initBal;
   double pf  = gross_loss > 0 ? gross_win / gross_loss : (gross_win > 0 ? 999 : 0);
   bool passed = (btBreaches == "");

   string js = "{";
   js += "\"run_id\":\"" + runId + "\",";
   js += "\"created_at\":\"" + Iso(TimeLocal()) + "\",";
   js += "\"source\":\"mt5-strategy-tester\",";
   js += "\"timeframe\":\"" + TfName(sigTF) + "\",";
   js += "\"tag\":\"" + JsonEsc(InpRunTag) + "\",";
   js += "\"server\":\"" + JsonEsc(AccountInfoString(ACCOUNT_SERVER)) + "\",";
   // Parameter names are the portal's setting keys (portal/strategies.py)
   string params = scalper ?
         "\"bias_tf\":" + (string)(int)InpScBiasTF + ",\"fast_ema\":" + (string)InpFastEMA + ",\"slow_ema\":" + (string)InpSlowEMA +
         ",\"atr_period\":" + (string)InpATRPeriod + ",\"sl_atr_mult\":" + DoubleToString(InpSLATRMult, 2) +
         ",\"body_atr\":" + DoubleToString(InpScBodyATR, 2) + ",\"range_atr\":" + DoubleToString(InpScRangeATR, 2) +
         ",\"spread_atr\":" + DoubleToString(InpScSpreadATR, 2) + ",\"max_entries\":" + (string)InpScMaxEntries +
         ",\"entry_gap_sec\":" + (string)InpScGapSec + ",\"add_atr\":" + DoubleToString(InpScAddATR, 2) +
         ",\"active_pct\":" + DoubleToString(InpScActivePct, 2) + ",\"entry_pct\":" + DoubleToString(InpScEntryPct, 2) +
         ",\"basket_pct\":" + DoubleToString(InpScBasketPct, 2) + ",\"basket_stop_pct\":" + DoubleToString(InpScStopPct, 2) +
         ",\"basket_target_pct\":" + DoubleToString(InpScTargetPct, 2) + ",\"trail_start_pct\":" + DoubleToString(InpScTrailPct, 2) +
         ",\"trail_give_pct\":" + DoubleToString(InpScGivePct, 2) + ",\"basket_minutes\":" + (string)InpScMaxMinutes +
         ",\"trend_exit\":" + (InpScTrendExit ? "true" : "false") : rizzy ?
         "\"bb_period\":" + (string)InpBBPeriod + ",\"pivot_bars\":" + (string)InpPivotBars +
         ",\"risk_in_swing\":" + (InpRiskInSwing ? "true" : "false") +
         ",\"early_exit\":" + (InpEarlyExit ? "true" : "false") + ",\"early_exit_pct\":" + DoubleToString(InpEarlyExitPct, 2) +
         ",\"custom_rr\":" + (InpCustomRR ? "true" : "false") + ",\"rizzy_rr\":" + DoubleToString(InpRizzyRR, 2) :
         "\"fast_ema\":" + (string)InpFastEMA + ",\"slow_ema\":" + (string)InpSlowEMA +
         ",\"atr_period\":" + (string)InpATRPeriod + ",\"sl_atr_mult\":" + DoubleToString(InpSLATRMult, 2) +
         ",\"rr\":" + DoubleToString(InpRR, 2);
   js += "\"strategy\":{\"name\":\"" + (scalper ? "gold-scalper" : rizzy ? "little-rizzy" : "ema-cross") + "\",\"version\":\"1.0\",\"params\":{\"timeframe\":\"" + EnumToString(sigTF) +
         "\",\"entry\":" + (string)(int)InpStrategy + "," + params +
         ",\"session\":\"" + (string)InpStartHour + "-" + (string)InpEndHour + "\"}},";
   js += "\"symbols\":[\"" + _Symbol + "\"],";
   js += "\"period\":{\"from\":\"" + from + "\",\"to\":\"" + to + "\"},";
   js += "\"initial_balance\":" + DoubleToString(initBal, 2) + ",";
   js += "\"prop_rules\":{\"max_trades_per_day\":" + (string)InpMaxTradesDay +
         ",\"lot_mode\":\"" + (scalper ? "basket" : InpUseFixedLot ? "fixed" : "risk") + "\",\"lot_size\":{\"" + _Symbol + "\":" + DoubleToString(InpFixedLot, 2) + "}" +
         ",\"max_daily_loss_pct\":" + DoubleToString(InpFirmDailyPct, 2) + ",\"max_drawdown_pct\":" + DoubleToString(InpFirmMaxPct, 2) +
         ",\"profit_target_pct\":" + DoubleToString(InpFirmTargetPct, 2) + "},";
   js += "\"metrics\":{\"net_profit\":" + DoubleToString(net, 2) +
         ",\"net_profit_pct\":" + DoubleToString(net / initBal * 100.0, 2) +
         ",\"trades\":" + (string)n +
         ",\"win_rate\":" + DoubleToString(n > 0 ? (double)wins / n * 100.0 : 0, 2) +
         ",\"profit_factor\":" + DoubleToString(pf, 2) +
         ",\"avg_r\":" + DoubleToString(n > 0 ? sumR / n : 0, 2) +
         ",\"max_drawdown_pct\":" + DoubleToString(btMaxDDPct, 2) +
         ",\"worst_day_pct\":" + DoubleToString(btWorstDayPct, 2) +
         ",\"avg_trades_per_day\":" + DoubleToString(btDays > 0 ? (double)n / btDays : 0, 2) + "},";
   js += "\"prop_check\":{\"passed\":" + (passed ? "true" : "false") + ",\"breaches\":[" + btBreaches + "],\"profit_target_reached\":" + (btTargetHit ? "true" : "false") + "}";
   js += "}";
   WriteText(dir + "\\run.json", js);
   Print("[BATMAN] Backtest results written to Common\\Files\\", dir);
  }
//+------------------------------------------------------------------+
