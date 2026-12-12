import { Plus, Search, X } from "lucide-react";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type StudyCondition } from "../api/client";
import { FIELDS, MAX_METRICS } from "../lib/study";

type Field = StudyCondition["field"];
type Metric = { fields: Field[]; name: string; note: string };
function metric(
  field: Field,
  note: string,
  name = FIELDS[field].label,
): Metric {
  return { fields: [field], name, note };
}

const sections: { name: string; metrics: Metric[] }[] = [
  {
    name: "连续走势",
    metrics: [
      metric("up_days", "收盘高于前收持续了几天", "连续上涨"),
      metric("down_days", "收盘低于前收持续了几天", "连续下跌"),
      {
        fields: ["previous_down_days", "up_days"],
        name: "先跌后涨",
        note: "紧邻的下跌和上涨各持续几天",
      },
      {
        fields: ["previous_up_days", "down_days"],
        name: "先涨后跌",
        note: "紧邻的上涨和下跌各持续几天",
      },
      metric("rising_days", "统计窗口内收盘上涨的天数"),
      metric("falling_days", "统计窗口内收盘下跌的天数"),
    ],
  },
  {
    name: "量价结构",
    metrics: [
      metric("prior_high_gap_pct", "收盘是否突破此前高点，不含当日"),
      metric("higher_high_days", "盘中高点有几天比前一天更高"),
      metric("higher_low_days", "盘中低点有几天比前一天更高"),
      metric("high_distance_pct", "收盘距含当天的最高点有多远"),
      metric("low_distance_pct", "收盘距含当天的最低点有多远"),
      metric("range_pct", "区间最高价相对最低价的涨幅"),
      metric("volatility_pct", "每日收益率的样本标准差，不年化"),
    ],
  },
  {
    name: "量能变化",
    metrics: [
      metric("volume_mean_ratio", "从相邻两期的成交量看放量或缩量"),
      metric("up_down_volume_ratio", "上涨日与下跌日成交量的均值比"),
      metric("amount_yi", "收盘时的当日成交金额"),
      metric("amount_mean_yi", "观察期内平均每天成交了多少"),
      metric("amount_mean_ratio", "相邻两期日均成交金额的比值"),
      metric("amount_peak_ratio", "最大单日成交额是区间中位数的几倍"),
    ],
  },
  {
    name: "区间表现",
    metrics: [
      metric("return_pct", "一段时间里涨跌了多少"),
      metric("position", "收盘位于区间高低点之间的什么位置"),
      metric("low_age", "最近一次区间低点距今多少天"),
      metric("trend_slope", "用每日斜率看价格方向"),
      metric("trend_efficiency", "净变化占累计波动的比例"),
      metric("max_drawdown_pct", "从区间内的收盘高点最多回落了多少"),
    ],
  },
  {
    name: "趋势持续性",
    metrics: [
      metric("min_segment_return_pct", "比较三个相邻区间，取最低涨幅"),
      metric("positive_segments", "拆成多个等长区间，有几段上涨"),
      metric("past_return_pct", "把截止日向前移，再看一段表现"),
      metric("return_ex_top2_pct", "观察涨幅是否集中在少数交易日"),
      metric("return_ex_top_pct", "自己指定剔除涨幅最高的几天"),
    ],
  },
  {
    name: "均线",
    metrics: [
      metric("ma_close", "指定交易日窗口内的平均收盘价"),
      metric("ma_bias_pct", "收盘价在均线上方或下方多少"),
      metric("ma_spread_pct", "两条不同周期的均线相差多少"),
      metric("ma_gap_abs_pct", "两条均线是否靠拢，只看距离"),
      metric("ma_change_pct", "一条均线与几天前相比变化多少"),
    ],
  },
  {
    name: "市值与换手",
    metrics: [
      metric("market_cap_yi", "截止日收盘总市值，单位为亿元"),
      metric("turnover_rate", "截止日的换手率"),
      metric("turnover_mean_pct", "区间内每天的平均换手率"),
      metric("turnover_sum_pct", "区间内各交易日换手率之和"),
      metric("turnover_max_pct", "区间内单日换手率的最高值"),
      metric("free_turnover_rate", "按自由流通股本计算当天换手率"),
      metric("free_turnover_mean_pct", "区间内自由流通换手率的日均值"),
      metric("free_turnover_max_pct", "区间内单日自由流通换手率的最高值"),
    ],
  },
  {
    name: "事件记录",
    metrics: [
      metric("top_list_days", "有几天登上龙虎榜"),
      metric("hm_detail_days", "有几天出现公开游资明细"),
      metric("limit_up_touch_days", "含盘中触及、收盘未封板的日期"),
    ],
  },
  {
    name: "波段与形态",
    metrics: [
      metric("swing_structure", "已确认的波峰和波谷怎样变化"),
      metric("swing_direction", "最后一个确认转折之后的方向"),
      metric("swing_count", "窗口内已走完多少段"),
      metric("shape_distance", "与指定股票某段收盘路径的距离", "形态检索"),
    ],
  },
  {
    name: "价格与成交",
    metrics: [
      metric("volume_ratio", "当日成交量相对历史均量的倍数"),
      metric("change_pct", "本日收盘相对前收的变化"),
      metric("gap_pct", "当日开盘相对前收的变化"),
      metric("body_pct", "本日收盘相对开盘的变化"),
      metric("candle_balance", "阳线数量减去阴线数量"),
      metric("bull_count", "统计窗口内收盘高于开盘的天数"),
      metric("bear_count", "统计窗口内收盘低于开盘的天数"),
      metric("joint_up_days", "每天都收阳且上涨"),
      metric("bull_days", "收盘高于开盘持续了几天"),
      metric("bear_days", "收盘低于开盘持续了几天"),
    ],
  },
];

export function TrendMetricLibrary({
  count,
  onPick,
  onClose,
  excludeReference,
}: {
  count: number;
  excludeReference?: boolean;
  onPick: (fields: Field[]) => void;
  onClose?: () => void;
}) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState(sections[0]!);
  const { data: catalog } = useQuery({
    queryKey: ["study-catalog"],
    queryFn: api.studyCatalog,
    staleTime: Infinity,
    retry: false,
  });
  const fields = new Map(catalog?.map((item) => [item.field, item]));
  const keyword = search.trim().toLowerCase();
  const matches = keyword
    ? sections.flatMap((section) =>
        section.metrics.filter((item) =>
          [
            section.name,
            item.name,
            item.note,
            ...item.fields.flatMap((field) => [
              field,
              FIELDS[field].label,
              fields.get(field)?.label,
            ]),
          ]
            .join(" ")
            .toLowerCase()
            .includes(keyword),
        ),
      )
    : category.metrics;
  const visible = matches.filter((metric) =>
    metric.fields.every(
      (field) =>
        (!excludeReference || field !== "shape_distance") &&
        (!fields.size || fields.has(field)),
    ),
  );

  return (
    <section className="metric-library" aria-label="选择指标">
      <div className="metric-tools">
        <div className="metric-library-tabs" role="group" aria-label="指标类别">
          {sections.map((section) => (
            <button
              type="button"
              key={section.name}
              aria-pressed={!keyword && category === section}
              onClick={() => {
                setSearch("");
                setCategory(section);
              }}
            >
              {section.name}
            </button>
          ))}
        </div>
        <label className="search-field">
          <Search size={16} />
          <input
            type="search"
            aria-label="查找指标"
            value={search}
            placeholder="搜索全部指标"
            onChange={(event) => setSearch(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") event.preventDefault();
            }}
          />
        </label>
        {onClose && (
          <button
            type="button"
            className="icon-button"
            aria-label="收起指标"
            onClick={onClose}
          >
            <X size={17} />
          </button>
        )}
      </div>
      <div className="metric-options">
        {visible.map((item) => (
          <button
            type="button"
            key={item.name}
            aria-label={item.name}
            disabled={count + item.fields.length > MAX_METRICS}
            onClick={() => onPick(item.fields)}
          >
            <span>
              <strong>{item.name}</strong>
              <small>{item.note}</small>
            </span>
            <Plus size={16} />
          </button>
        ))}
      </div>
      {!visible.length && (
        <p className="muted">
          没有找到这个指标。
          <button
            type="button"
            className="small-link"
            onClick={() => setSearch("")}
          >
            清除搜索
          </button>
        </p>
      )}
    </section>
  );
}
