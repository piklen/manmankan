/** 只在用户点击时生成文件，避免大结果在每次渲染时重复序列化。 */
export function downloadJson(value: unknown, filename: string) {
  const blob = new Blob([JSON.stringify(value)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
