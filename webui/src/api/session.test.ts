import { afterEach, expect, it, vi } from "vitest";
import { api } from "./client";
import { restoreSession } from "./session";

afterEach(() => {
  vi.unstubAllGlobals();
  document.head.innerHTML = "";
  history.replaceState(null, "", "/");
  sessionStorage.clear();
});

it("进入后清理启动凭据，同一标签页刷新仍能读取自选", async () => {
  const meta = document.createElement("meta");
  meta.name = "kan-session";
  meta.content = "session-for-test";
  document.head.append(meta);
  history.replaceState({ idx: 1 }, "", "/stock/600519?_kan_session=session-for-test&as_of=2026-01-05#chart");
  expect(restoreSession()).toBe(true);
  expect(location.search).toBe("?as_of=2026-01-05");
  expect(location.hash).toBe("#chart");
  expect(history.state).toEqual({ idx: 1 });
  meta.content = "";
  expect(restoreSession()).toBe(true);
  const fetch = vi.fn(async (_url: string, _init: RequestInit) => new Response("[]"));
  vi.stubGlobal("fetch", fetch);
  await api.watchlist();
  const headers = new Headers(fetch.mock.calls[0]?.[1].headers);
  expect(headers.get("x-kan-session")).toBe("session-for-test");
});

it("没有会话时不启用工作区，服务重启后给出重新打开的方式", async () => {
  expect(restoreSession()).toBe(false);
  vi.stubGlobal("fetch", async () => new Response("{}", { status: 401 }));
  await expect(api.watchlist()).rejects.toThrow("从运行 kan 的终端");
});
