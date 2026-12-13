import { Link } from "react-router-dom";
import type { ProgramPlan } from "../api/client";

const sourceNames = new Map([
  ["daily+adj_factor", "日线与复权因子"],
  ["daily+adj_factor/continuity", "复权连续性待复查"],
  ["cyq_perf", "筹码观测日"],
  ["daily_basic", "换手与市值"],
  ["top_list", "龙虎榜"],
  ["hm_detail", "游资明细"],
  ["stk_limit", "涨跌停价格"],
  ["stk_limit/up_down", "每日涨跌停价格"],
  ["suspend_d", "停复牌记录"],
  ["historical_scope/stock_basic+namechange+index_member_all", "历史上市、简称与行业"],
  ["daily_basic/valuation", "估值与市值"],
  ["moneyflow", "资金流向"],
]);

export function ProgramDataPlan({ plan }: { plan: ProgramPlan }) {
  return (
    <section className="program-plan" aria-label="本机数据检查">
      <header>
        <h3>本机数据检查</h3>
        <Link to="/data">查看数据来源</Link>
      </header>
      <p>
        {plan.first_date} 至 {plan.as_of} · 采样 {plan.sample_days} 日 · 公式回看 {plan.formula_history}{" "}
        日 · 指标需要 {plan.metric_bars} 根日线
        {plan.combinations > 1 && ` · ${plan.combinations} 组参数`}
      </p>
      {plan.sources.map(({ source, sessions, first_date, last_date, missing_dates }) => (
        <div key={source}>
          <strong title={source}>
            {sourceNames.get(source) ?? source.replace(/^market\//, "环境 · ").replace(/^index_daily\//, "指数 ").replace(/^fund_daily\//, "ETF 日线 ").replace(/^fund_adj\//, "ETF 复权因子 ")}
          </strong>
          <span>
            {first_date} 至 {last_date} · {source.endsWith("continuity") ? "核查范围" : "有资料"} {source.endsWith("continuity") ? sessions : sessions - missing_dates.length + " / " + sessions} 日
          </span>
          {missing_dates.length ? (
            <details>
              <summary>缺 {missing_dates.length} 日 · 查看日期</summary>
              <p>{missing_dates.join("、")}</p>
            </details>
          ) : (
            <span>无日期缺口</span>
          )}
        </div>
      ))}
      {plan.notes.map((note) => (
        <p key={note}>{note}</p>
      ))}
    </section>
  );
}
