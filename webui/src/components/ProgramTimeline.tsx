import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { useLayoutEffect, useMemo, useRef } from "react";
import { Link } from "react-router-dom";
import type { ProgramResult } from "../api/client";
import { changeLabels, type Change, type TimelineFollow } from "../lib/follow";
import { number, percent } from "../lib/format";
import { Button } from "./ui";
import "../styles/program-timeline.css";

type Day = NonNullable<NonNullable<ProgramResult["analysis"]>["timeline"]>[number];
const states = {
  baseline: ["—", "命中"],
  entered: ["未命中", "命中"],
  continued: ["命中", "命中"],
  exited: ["命中", "未命中"],
  previous_unknown: ["未知", "命中"],
  current_unknown: ["命中", "未知"],
  joined: ["范围外", "命中"],
  left: ["命中", "范围外"],
} as const;
const groups = {
  ...changeLabels,
  previous_unknown: "未知 → 命中",
  current_unknown: "命中 → 未知",
  joined: "范围外 → 命中",
  left: "命中 → 范围外",
};
type Group = keyof typeof groups;
export type TimelineView = { date: string; group: Group; search: string; page: number };
const matchedGroups = ["baseline", "entered", "continued", "previous_unknown", "joined"] as const;
const pageSize = 12;

function canFollow(group: Group): group is Change {
  return Object.hasOwn(changeLabels, group);
}

function ratio(day: Day) {
  return day.matched_pct == null ? "占比未知" : percent(day.matched_pct, 2);
}

function DailyChart({ days, current, select }: { days: Day[]; current: Day; select: (day: Day) => void }) {
  const active = useRef<HTMLButtonElement>(null);
  // 只移动图内的横轴，切换日期时保留页面的纵向位置。
  useLayoutEffect(() => {
    const bar = active.current;
    const chart = bar?.parentElement;
    if (!bar || !chart) return;
    const end = bar.offsetLeft + bar.offsetWidth;
    if (end > chart.scrollLeft + chart.clientWidth) chart.scrollLeft = end - chart.clientWidth;
    else if (bar.offsetLeft < chart.scrollLeft) chart.scrollLeft = bar.offsetLeft;
  }, [current]);
  const tickStep = Math.min(4, Math.ceil(days.length / 4));
  const peak = Math.max(...days.map((day) => day.matched_pct ?? 0)) || 100;
  return (
    <section>
      <header className="timeline-heading">
        <h3>每日命中占比 · {days.length} 个交易日</h3>
        <label>
          核对日期
          <select value={current.date} onChange={(e) => select(days[e.target.selectedIndex]!)}>
            {days.map((day) => (
              <option key={day.date} value={day.date}>
                {day.date} · {number(day.matched, 0)} / {number(day.evaluated, 0)}
              </option>
            ))}
          </select>
        </label>
      </header>
      <p>命中数 ÷ 当日可判断数。点击日期查名单，缺少分母时留空。</p>
      <div className="timeline-chart">
        <div className="timeline-axis"><span>{percent(peak, 2)}</span><span>0%</span></div>
        <div className="timeline-bars" role="group" aria-label="逐日命中占比">
          {days.map((day, i) => {
            const label = `${day.date} · 命中 ${day.matched} / 可判断 ${day.evaluated} · ${ratio(day)}`;
            return (
              <button
                key={day.date}
                type="button"
                aria-label={label}
                title={label}
                aria-pressed={day === current}
                tabIndex={-1}
                ref={day === current ? active : null}
                onClick={() => select(day)}
              >
                {day.matched_pct != null && (
                  <i style={{ height: `${day.matched_pct / peak * 100}%` }} />
                )}
                {(days.length - 1 - i) % tickStep === 0 && <span>{day.date.slice(5)}</span>}
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}

function DayMembers({ day, names, historical, view, onView, onFollow }: {
  day: Day;
  names?: Record<string, string>;
  historical?: boolean;
  view: TimelineView;
  onView: (view: TimelineView) => void;
  onFollow?: TimelineFollow;
}) {
  const { group, search, page } = view;
  const members = useMemo(() => {
    const keys = group === "matched" ? matchedGroups : [group];
    return keys.flatMap((key) =>
      day.codes[key].map((code) => ({ code, states: states[key] })),
    ).sort((a, b) => a.code.localeCompare(b.code));
  }, [day, group]);
  const query = search.trim().toLowerCase();
  const rows = query ? members.filter(({ code }) =>
    code.includes(query) || names?.[code]?.toLowerCase().includes(query),
  ) : members;
  const { changes, previous_date: previous } = day;
  return (
    <section aria-label="当日名单变化">
      <h3>{day.date} · 命中 {number(day.matched, 0)} / 可判断 {number(day.evaluated, 0)} · {ratio(day)}</h3>
      <p>
        范围内 {number(day.total, 0)} 只 · 未知 {number(day.missing, 0)} 只 ·{" "}
        {day.eligible ? `实际入样 ${number(day.events, 0)} 次` : "非入样日"}
        {changes
          ? ` · 与 ${previous} 两日均可判断 ${number(changes.comparable, 0)} 只`
          : " · 缺少前一交易日，无法判断名单变化"}
      </p>
      {changes && (
        <div className="timeline-groups" role="group" aria-label="按两日状态查看名单">
          {(Object.keys(groups) as Group[]).map((key) => (
            <button
              type="button"
              key={key}
              aria-pressed={key === group}
              onClick={() => onView({ ...view, group: key, page: 0 })}
            >
              {groups[key]} <strong>{number(key === "matched" ? day.matched : changes[key], 0)}</strong>
            </button>
          ))}
        </div>
      )}
      <div className="program-find">
        <label className="search-field">
          <Search size={16} />
          <input
            aria-label="查找逐日名单代码或简称"
            type="search"
            placeholder="输入股票代码或简称"
            value={search}
            onChange={(e) => onView({ ...view, search: e.target.value, page: 0 })}
          />
        </label>
        <span>{groups[group]} {number(rows.length, 0)} 只 · 点击状态查看日线</span>
        {onFollow && canFollow(group) && members.length > 0 && (
          <Button
            type="button"
            variant="secondary"
            onClick={() => onFollow(day.date, group, members.map(({ code }) => code))}
          >
            {query ? `追踪全部 ${number(members.length, 0)} 只` : "追踪这组"}
          </Button>
        )}
      </div>
      {rows.length ? (
        <div className="table-scroll">
          <table aria-label="逐日名单">
            <thead>
              <tr>
                <th>{historical ? "截止日简称" : "股票"}</th>
                {previous && <th>{previous}</th>}
                <th>{day.date}</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(page * pageSize, (page + 1) * pageSize).map(({ code, states }) => (
                <tr key={code}>
                  <td>{names?.[code] ? <>{names[code]}<small>{code}</small></> : code}</td>
                  {[previous, day.date].map((date, i) => date && (
                    <td key={date}>
                      <Link to={`/stock/${code}?date=${date}`} aria-label={`${code} ${date} ${states[i]}，查看日线`}>
                        {states[i]}
                      </Link>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>{query ? "本组没有匹配该代码的股票。" : "这一天该组没有成员。"}</p>
      )}
      {rows.length > pageSize && (
        <div className="pagination">
          <Button variant="ghost" disabled={!page} onClick={() => onView({ ...view, page: page - 1 })}>
            <ChevronLeft size={16} /> 上一页
          </Button>
          {page + 1} / {Math.ceil(rows.length / pageSize)}
          <Button
            variant="ghost"
            disabled={(page + 1) * pageSize >= rows.length}
            onClick={() => onView({ ...view, page: page + 1 })}
          >
            下一页 <ChevronRight size={16} />
          </Button>
        </div>
      )}
    </section>
  );
}

export function ProgramTimeline({ days, names, historical, view, onView, onFollow }: {
  days: Day[];
  names?: Record<string, string>;
  historical?: boolean;
  view?: TimelineView;
  onView: (view: TimelineView) => void;
  onFollow?: TimelineFollow;
}) {
  const day = days.find((d) => d.date === view?.date) ?? days.at(-1);
  if (!day) return null;
  const initial = (item: Day): TimelineView => ({ date: item.date, group: "matched", search: "", page: 0 });
  return (
    <section className="program-report program-timeline" aria-label="逐日变化">
      <DailyChart days={days} current={day} select={(item) => onView(initial(item))} />
      <DayMembers
        day={day}
        names={names}
        historical={historical}
        view={view?.date === day.date ? view : initial(day)}
        onView={onView}
        onFollow={onFollow}
      />
    </section>
  );
}
