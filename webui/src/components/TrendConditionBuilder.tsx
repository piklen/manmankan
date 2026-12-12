import { X } from "lucide-react";
import type { StudyCondition } from "../api/client";
import {
  ENUM_VALUES,
  FIELDS,
  OPERATORS,
  type ConditionDraft,
} from "../lib/study";
import {
  blankCondition,
  DAY_OPERATORS,
  directionalDays,
  countedDays,
} from "../lib/screener";

export function TrendConditionBuilder({
  conditions,
  onChange,
  excludeReference,
  literal,
}: {
  conditions: ConditionDraft[];
  excludeReference?: boolean;
  literal?: boolean;
  onChange: (items: ConditionDraft[]) => void;
}) {
  const update = (id: number, changes: Partial<ConditionDraft>) =>
    onChange(
      conditions.map((item) =>
        item.id === id ? { ...item, ...changes } : item,
      ),
    );

  return conditions.map((item, index) => {
    if (!item.field) return null;
    const meta = FIELDS[item.field];
    const enumerated = ENUM_VALUES[item.field];
    const directional = directionalDays.has(item.field);
    const days = directional || countedDays.has(item.field);
    const label = `条件 ${index + 1}`;
    return (
      <div
        className="trend-condition-row"
        key={item.id}
        id={`trend-rule-${item.id}`}
      >
        <select
          className="trend-field"
          aria-label={`${label} 字段`}
          value={item.field}
          onChange={(event) => {
            const next = event.target.value as StudyCondition["field"];
            update(item.id, blankCondition(item.id, next));
          }}
        >
          {Object.entries(FIELDS)
            .filter(([key]) => !excludeReference || key !== "shape_distance")
            .map(([key, field]) => (
              <option key={key} value={key}>
                {field.label}
              </option>
            ))}
        </select>
        <button
          type="button"
          className="icon-button"
          aria-label={`删除${label}`}
          onClick={() =>
            onChange(conditions.filter((condition) => condition.id !== item.id))
          }
        >
          <X size={17} />
        </button>
        {meta.window && (
          <label className="trend-window">
            {item.field === "min_segment_return_pct" ? "每段" : "最近"}
            <span className="input-unit">
              <input
                aria-label={`${label} 观察窗口`}
                type="number"
                min={item.field === "return_ex_top2_pct" ? 3 : 2}
                max="360"
                value={item.window}
                placeholder="天数"
                onChange={(event) =>
                  update(item.id, { window: event.target.value })
                }
              />
              <span>交易日</span>
            </span>
          </label>
        )}
        {enumerated ? (
          <select
            aria-label={`${label} 波段状态`}
            value={item.value}
            onChange={(event) =>
              update(item.id, { operator: "eq", value: event.target.value })
            }
          >
            <option value="">选择要找的状态</option>
            {Object.entries(enumerated).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        ) : (
          <div className="trend-comparison">
            <select
              aria-label={`${label} 比较关系`}
              value={item.operator}
              onChange={(event) =>
                update(item.id, {
                  operator: event.target.value as StudyCondition["operator"],
                })
              }
            >
              {Object.entries(
                days && !literal
                  ? {
                      ...DAY_OPERATORS,
                      ...(item.operator === "gt" ? { gt: "多于" } : {}),
                      ...(item.operator === "lt" ? { lt: "少于" } : {}),
                    }
                  : OPERATORS,
              ).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
            <span className="input-unit">
              <input
                aria-label={`${label} 数值`}
                type="number"
                step={days && !literal ? "1" : "any"}
                value={item.value}
                placeholder={days ? "天数" : "数值"}
                onChange={(event) =>
                  update(item.id, { value: event.target.value })
                }
              />
              <span>{meta.unit}</span>
            </span>
          </div>
        )}
        <p className="field-hint">
          {meta.detail}
          {!literal && directional && item.operator === "lte" && (
            <b>该方向须已持续：1–{item.value || "N"} 天。</b>
          )}
        </p>
      </div>
    );
  });
}
