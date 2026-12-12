import type { StudyCondition } from "../api/client";
import { FIELDS, minWindow, type MetricDraft } from "../lib/study";

// 同一个参数在筛选、对照、展示列和历史编辑中使用相同的名称和单位。
export function MetricWindows({
  field,
  draft,
  label,
  mode,
  onChange,
}: {
  field: StudyCondition["field"];
  draft: MetricDraft;
  label: string;
  mode: "screen" | "study" | "column";
  onChange: (patch: Partial<MetricDraft>) => void;
}) {
  const { window, secondary } = FIELDS[field];
  if (!window) return null;
  const primary =
    secondary?.primary ??
    (field === "min_segment_return_pct"
      ? "每段"
      : mode === "study"
        ? "区间窗口"
        : mode === "column"
          ? ""
          : "最近");
  const input = (
    key: keyof MetricDraft,
    title: string,
    unit: string,
    min: number,
    max: number,
  ) => (
    <label
      className={
        mode === "study"
          ? "condition-window"
          : mode === "column"
            ? "column-window"
            : "trend-window"
      }
    >
      {title}
      <span className="input-unit">
        <input
          aria-label={`${label} ${key === "secondary" ? title : mode === "study" ? "区间窗口" : "观察窗口"}`}
          type="number"
          min={min}
          max={max}
          value={draft[key] ?? ""}
          placeholder={unit === "段" ? "段数" : "天数"}
          onChange={(event) => onChange({ [key]: event.target.value })}
        />
        <span>{unit}</span>
      </span>
    </label>
  );
  return (
    <>
      {input(
        "window",
        primary,
        mode === "screen" && !secondary ? "交易日" : "日",
        minWindow(field),
        360,
      )}
      {secondary &&
        input(
          "secondary",
          secondary.label,
          secondary.unit,
          secondary.min,
          secondary.max,
        )}
    </>
  );
}
