"use client";
// 시연용 시뮬레이션 시계 + 지금 보고 있는 손님.
// 합성 데이터의 날짜(예: 2026-11-27)에 맞춰 시각을 고르면 그 시각의 시세·장애 상태로 동작한다.
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

type Sim = {
  at: string; // ISO8601 KST
  setAt: (v: string) => void;
  customerId: string;
  setCustomerId: (v: string) => void;
};

const Ctx = createContext<Sim | null>(null);
const DEFAULT_AT = "2026-11-27T09:05:00+09:00";

function load(key: string, fallback: string) {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

export function SimProvider({ children }: { children: ReactNode }) {
  const [at, setAtState] = useState(DEFAULT_AT);
  const [customerId, setCid] = useState("C000001");
  useEffect(() => {
    setAtState(load("sim.at", DEFAULT_AT));
    setCid(load("sim.customer", "C000001"));
  }, []);
  const save = (k: string, v: string) => {
    try {
      localStorage.setItem(k, v);
    } catch {}
  };
  return (
    <Ctx.Provider
      value={{
        at,
        setAt: (v) => (setAtState(v), save("sim.at", v)),
        customerId,
        setCustomerId: (v) => (setCid(v), save("sim.customer", v)),
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export function useSim(): Sim {
  const s = useContext(Ctx);
  if (!s) throw new Error("SimProvider missing");
  return s;
}

/** "2026-11-27T09:05:00+09:00" ↔ <input type=datetime-local> 값 */
export const toLocalInput = (iso: string) => iso.slice(0, 16);
export const fromLocalInput = (v: string) => `${v}:00+09:00`;
export const hhmm = (iso: string | null | undefined) => (iso ? iso.slice(11, 16) : "-");

/** 시뮬레이션 시각을 분 단위로 옮긴다 */
export function shift(iso: string, minutes: number): string {
  const d = new Date(iso);
  d.setMinutes(d.getMinutes() + minutes);
  const k = new Date(d.getTime() + 9 * 3600_000).toISOString().slice(0, 19);
  return `${k}+09:00`;
}

/** 화면마다 신분이 고정된다: 손님 화면은 X-Customer-Id(고를 손님), 운영 화면은 X-Role: ops */
export function SimBar({ as }: { as: "customer" | "ops" | "counselor" }) {
  const { at, setAt, customerId, setCustomerId } = useSim();
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <label className="flex items-center gap-1">
        <span className="text-muted">시뮬레이션 시각</span>
        <input
          type="datetime-local"
          className="input"
          value={toLocalInput(at)}
          onChange={(e) => e.target.value && setAt(fromLocalInput(e.target.value))}
        />
      </label>
      {[-10, -1, 1, 10].map((m) => (
        <button key={m} className="btn-ghost" onClick={() => setAt(shift(at, m))}>
          {m > 0 ? `+${m}분` : `${m}분`}
        </button>
      ))}
      {as !== "ops" ? (
        <label className="flex items-center gap-1">
          <span className="text-muted">{as === "customer" ? "손님으로 로그인" : "상담 중인 손님"}</span>
          <input
            className="input w-28"
            value={customerId}
            onChange={(e) => setCustomerId(e.target.value.trim())}
          />
        </label>
      ) : (
        <span className="tag bg-accent/15 text-accent">운영자로 로그인</span>
      )}
    </div>
  );
}
