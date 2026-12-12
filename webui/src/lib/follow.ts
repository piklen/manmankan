import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import type { FollowResult, MatchedSource } from "../api/client";

export const followKey = ["follow-workspace"];
export const changeLabels = {
  matched: "当日命中",
  entered: "新增",
  continued: "持续",
  exited: "退出",
};
export type Change = keyof typeof changeLabels;
export type TimelineFollow = (date: string, change: Change, codes: string[]) => void;
export type FollowInput = {
  file: File;
  group: string;
  groups: string[];
  experiment: boolean;
  days: string[];
  day: string;
  change: Change;
};
export type FollowWorkspace = {
  input?: FollowInput;
  origin?: string;
  source?: MatchedSource;
  result?: FollowResult;
  asOf: string;
  windows: string;
  benchmark: string;
};
export const initialFollow = { asOf: "", windows: "1, 3, 5, 10, 20", benchmark: "" };

/** 只在本次应用会话传递服务返回的整组名单，不写入地址栏或浏览器历史。 */
export function useTimelineFollow(title: string): TimelineFollow {
  const client = useQueryClient();
  const navigate = useNavigate();
  return (day, change, codes) => {
    client.setQueryData<FollowWorkspace>(followKey, {
      ...initialFollow,
      origin: `${title} · ${day} · ${changeLabels[change]}`,
      source: { event_date: day, codes },
    });
    navigate("/studies/follow");
  };
}
