// 仅在当前标签页保存启动凭据，不向同一主机上的其他端口发送 Cookie。
const storageKey = "manmankan.session";
export let sessionToken = "";

export function restoreSession(): boolean {
  const url = new URL(window.location.href);
  const embedded = document.querySelector<HTMLMetaElement>(
    'meta[name="kan-session"]',
  )?.content;
  // Vite 开发服务器只提供模板，本机应用由服务端验证后写入。
  sessionToken =
    embedded === "__KAN_SESSION_TOKEN__"
      ? (url.searchParams.get("_kan_session") ?? "")
      : (embedded ?? "");
  try {
    if (sessionToken) sessionStorage.setItem(storageKey, sessionToken);
    else sessionToken = sessionStorage.getItem(storageKey) ?? "";
  } catch {
    // 用户禁用了存储时，当前页面仍可通过内存中的会话访问。
  }
  if (url.searchParams.has("_kan_session")) {
    url.searchParams.delete("_kan_session");
    history.replaceState(history.state, "", url);
  }
  return Boolean(sessionToken);
}
