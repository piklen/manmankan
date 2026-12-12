export const parameters = new Map<
  string,
  {
    label: string;
    hint: string;
    valid: (n: number) => boolean;
    formula: (n: number) => string;
  }
>([
  [
    "pullback",
    {
      label: "此前多少个交易日内出现突破",
      hint: "填写 1–360 之间的整数",
      valid: (n) => Number.isInteger(n) && n >= 1 && n <= 360,
      formula: (n) => `then(breakout, pullback, ${n})`,
    },
  ],
  [
    "peers",
    {
      label: "最低百分位",
      hint: "填写 0–100 之间的数值",
      valid: (n) => n >= 0 && n <= 100,
      formula: (n) => `rank >= ${n} and spread > 0`,
    },
  ],
  [
    "index",
    {
      label: "相对指数上穿幅度（百分点）",
      hint: "可填负数、零或正数",
      valid: Number.isFinite,
      formula: (n) => `cross_above(spread, ${n})`,
    },
  ],
  [
    "regime",
    {
      label: "放量当日的市场上涨占比下限（%）",
      hint: "填写 0–100 之间的数值",
      valid: (n) => n >= 0 && n <= 100,
      formula: (n) => `放量 and 上涨占比 >= ${n}`,
    },
  ],
  [
    "disclosure",
    {
      label: "净利润同比下限（%）",
      hint: "可填负数、零或正数",
      valid: Number.isFinite,
      formula: (n) => `净利同比 >= ${n}`,
    },
  ],
  [
    "intraday",
    {
      label: "开盘半小时涨跌幅下限（%）",
      hint: "可填负数、零或正数",
      valid: Number.isFinite,
      formula: (n) => `早盘变化 >= ${n}`,
    },
  ],
]);

const sampleEvents = [
  ["收盘高于开盘", "close > open"],
  ["收盘低于开盘", "close < open"],
  ["有收盘价", "close > 0"],
] as const;

export function ProgramEvent({
  source,
  value,
  parameterValue,
  update,
}: {
  source?: string;
  value: string;
  parameterValue?: string;
  update: (event: string, parameter?: string) => void;
}) {
  const parameter = source ? parameters.get(source) : undefined;
  return (
    <div className="event-entry">
      {parameter ? (
        <label>
          {parameter.label}
          <input
            type="number"
            step={source === "pullback" ? "1" : "any"}
            placeholder={parameter.hint}
            value={parameterValue ?? ""}
            onChange={(e) => {
              const next = e.target.value;
              const n = Number(next);
              update(next.trim() && parameter.valid(n) ? parameter.formula(n) : "", next);
            }}
          />
        </label>
      ) : (
        <div className="event-picker" role="group" aria-label="填写事件条件">
          <span>点选基础事件</span>
          {sampleEvents.map(([title, formula]) => (
            <button
              key={formula}
              type="button"
              aria-pressed={value === formula}
              onClick={() => update(formula)}
            >
              {title}
            </button>
          ))}
        </div>
      )}
      <label>
        事件条件
        <textarea
          aria-label="事件条件"
          rows={Math.min(4, Math.max(1, Math.ceil(value.length / 60)))}
          spellCheck={false}
          maxLength={1024}
          className="program-expression"
          placeholder={
            parameter ? "填写参数生成公式，或直接改写为自定义事件" : "点选生成公式，也可以自己填写"
          }
          value={value}
          onChange={(e) => update(e.target.value)}
        />
      </label>
    </div>
  );
}
